"""Render a patient-controlled GP report as a local PDF."""

import math
import os
import unicodedata
from datetime import date, datetime, time
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from .chart_data import date_axis_ticks, fit_axis_ticks, value_axis_ticks
from .report_data import ReportData


NAVY = colors.HexColor("#123d62")
PALE = colors.HexColor("#e7f2f8")
GREY = colors.HexColor("#596a77")
FONT = "ReportArial"
BOLD = "ReportArialBold"
BODY_FONT_SIZE = 9
OBSERVATION_ICON_SIZE = 18


def register_report_fonts():
    fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name, filename in ((FONT, "arial.ttf"), (BOLD, "arialbd.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            path = fonts / filename
            if not path.is_file():
                raise OSError("Arial fonts are required to generate a report. Check the Windows fonts installation.")
            pdfmetrics.registerFont(TTFont(name, str(path)))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)


def check_text(text):
    for character in text:
        if character in "\n\t":
            continue
        if ord(character) < 32 or ord(character) == 127:
            raise ValueError("Report text contains an unsupported control character.")
        category = unicodedata.category(character)
        name = unicodedata.name(character, "")
        needs_shaping = category.startswith("M") or unicodedata.bidirectional(character) in ("R", "AL", "AN")
        unsupported_script = category.startswith("L") and not any(
            script in name for script in ("LATIN", "GREEK", "CYRILLIC")
        )
        if (needs_shaping or unsupported_script or ord(character) > 0xFFFF
                or ord(character) not in pdfmetrics.getFont(FONT).face.charWidths):
            raise ValueError(
                f"The report font cannot display character U+{ord(character):04X}. "
                "Check the saved details and notes before generating the report."
            )
    return escape(text).replace("\n", "<br/>").replace("\t", "    ")


def rounded_average(values):
    value = sum(values) / len(values)
    return math.floor(value + 0.5) if value >= 0 else math.ceil(value - 0.5)


def display_date(value):
    return value.strftime("%d/%m/%Y")


class ReadingChart(Flowable):
    def __init__(self, readings, pulse=False, start=None, end=None):
        super().__init__()
        self.readings = readings
        self.pulse = pulse
        self.start = start
        self.end = end
        self.width = 480
        self.height = 175

    def draw(self):
        canvas = self.canv
        left, right, bottom, top = 38, self.width - 12, 32, self.height - 25
        canvas.setFont(FONT, BODY_FONT_SIZE)
        if not self.readings:
            canvas.setFillColor(GREY)
            canvas.drawCentredString((left + right) / 2, (bottom + top) / 2, "No measurements in this period")
            return
        series = (
            (("Pulse", colors.HexColor("#16806a"), [r.pulse for r in self.readings]),)
            if self.pulse else (
                ("Systolic", colors.HexColor("#d5681c"), [r.systolic for r in self.readings]),
                ("Diastolic", colors.HexColor("#0878a7"), [r.diastolic for r in self.readings]),
            )
        )
        values = [value for _, _, items in series for value in items]
        ticks = value_axis_ticks(values, max(1, int((top - bottom) // 38) - 1))
        low, high = ticks[0], ticks[-1]
        units = "bpm" if self.pulse else "mmHg"
        left = max(
            left, max(pdfmetrics.stringWidth(f"{value} {units}", FONT, BODY_FONT_SIZE) for value in ticks) + 10,
        )
        first_day = self.start if self.start is not None else self.readings[0].timestamp.date()
        last_day = self.end if self.end is not None else self.readings[-1].timestamp.date()
        first = datetime.combine(first_day, time.min)
        last = datetime.combine(last_day, time.max)
        duration = (last - first).total_seconds()
        for value in ticks:
            y = bottom + (top - bottom) * (value - low) / (high - low)
            canvas.setStrokeColor(colors.HexColor("#e3e9ee"))
            canvas.line(left, y, right, y)
            canvas.setFillColor(GREY)
            canvas.drawRightString(left - 5, y - 2, f"{value} {units}")
        canvas.setStrokeColor(GREY)
        canvas.line(left, bottom, right, bottom)
        canvas.line(left, bottom, left, top)
        for series_index, (name, color, items) in enumerate(series):
            canvas.setStrokeColor(color)
            canvas.setFillColor(color)
            points = []
            for reading, value in zip(self.readings, items):
                x = left + (right - left) * (reading.timestamp - first).total_seconds() / duration
                y = bottom + (top - bottom) * (value - low) / (high - low)
                points.append((x, y))
            for start, end in zip(points, points[1:]):
                canvas.line(*start, *end)
            for x, y in points:
                canvas.circle(x, y, 1.6, stroke=0, fill=1)
            canvas.drawString(left + series_index * 90, self.height - 8, name)
        canvas.setFillColor(GREY)
        def label_width(label):
            return pdfmetrics.stringWidth(label, FONT, BODY_FONT_SIZE)

        def label_position(timestamp, label):
            x = left + (right - left) * (timestamp - first).total_seconds() / duration
            half_width = label_width(label) / 2
            return max(half_width, min(self.width - half_width, x))

        dates = fit_axis_ticks(date_axis_ticks(first_day, last_day), label_position, label_width)
        for timestamp, label in dates:
            canvas.drawCentredString(label_position(timestamp, label), 15, label)
        canvas.drawCentredString((left + right) / 2, 2, "Time" if first_day == last_day else "Date")


def build_report_pdf(data: ReportData, destination):
    register_report_fonts()
    normal = ParagraphStyle(
        "report", fontName=FONT, fontSize=BODY_FONT_SIZE, leading=12, textColor=NAVY, wordWrap="CJK",
    )
    section_style = ParagraphStyle("section", parent=normal, fontName=BOLD, fontSize=11, leading=14, spaceBefore=8, spaceAfter=5, keepWithNext=True)
    title_style = ParagraphStyle("title", parent=normal, fontName=BOLD, fontSize=19, leading=22)
    subtitle_style = ParagraphStyle("subtitle", parent=normal, fontSize=9, leading=12)

    def text(value, style=normal):
        return Paragraph(check_text(str(value)), style)

    def section(title):
        return Paragraph(check_text(title), section_style)

    def table(headers, rows, widths):
        content = [[text(value) for value in headers]]
        content.extend([
            [value if isinstance(value, (Flowable, list)) else text(value) for value in row]
            for row in rows
        ])
        result = Table(content, colWidths=widths, repeatRows=1, splitInRow=1, hAlign="LEFT")
        result.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), PALE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cadbe5")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        return result

    document = SimpleDocTemplate(
        str(destination), pagesize=A4, leftMargin=48, rightMargin=48, topMargin=36, bottomMargin=40,
        title="Patient-controlled blood pressure report", author="MeaTabularBP",
    )
    width = A4[0] - 108
    assets = Path(__file__).parent / "assets"
    logo = assets / "report_logo.png"
    heading = Table([
        [[text("Blood Pressure Report", title_style),
          text("Patient-maintained record for review by your GP", subtitle_style)], Image(str(logo), width=76, height=76)]
    ], colWidths=[width - 84, 84])
    heading.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    patient, gp = data.patient, data.gp

    def details(items):
        return "\n".join(f"{label}: {value}" for label, value in items if value)

    patient_text = details((
        ("Name", patient.name), ("Date of birth", display_date(date.fromisoformat(patient.date_of_birth))),
        ("Address", ", ".join(filter(None, (patient.address_line_1, patient.address_line_2, patient.town_city, patient.county, patient.postcode)))),
        ("Telephone", patient.telephone), ("Email", patient.email), ("CHI number", patient.chi_number),
        ("Health reference", patient.health_reference),
    ))
    gp_text = details((
        ("General practitioner", gp.practitioner_name), ("Practice", gp.practice_name),
        ("Address", ", ".join(filter(None, (gp.address_line_1, gp.address_line_2, gp.town_city, gp.county, gp.postcode)))),
        ("Telephone", gp.telephone), ("Email", gp.email),
    )) if gp is not None else ""
    period = "All measurements" if data.options.start is None else (
        f"{display_date(data.options.start)} to {display_date(data.options.end)} (inclusive)"
    )
    identity = [
        heading,
        text(f"Reporting period: {period}    |    Generated: {data.generated_at.strftime('%d/%m/%Y %H:%M')}"),
        section("Patient and general practitioner details"),
        table(("Patient", "General practitioner"), [(patient_text, gp_text or "Not supplied")], [width / 2] * 2),
    ]
    identity_height = sum(
        item.wrap(width, document.height)[1] + item.getSpaceBefore() + item.getSpaceAfter()
        for item in identity
    )
    if identity_height > document.height - 18:
        raise ValueError("Patient and GP details are too long to fit on the first page. Review them in Settings.")
    story = [
        *identity,
        section("Measurement summary"),
        text("Descriptive statistics for individual measurements within the selected period. Averages are rounded to whole numbers."),
        Spacer(1, 4),
    ]
    if data.readings:
        summary = []
        for label, attr, unit in (("Systolic", "systolic", "mmHg"), ("Diastolic", "diastolic", "mmHg"), ("Pulse", "pulse", "bpm")):
            values = [getattr(reading, attr) for reading in data.readings]
            summary.append((label, str(rounded_average(values)), str(min(values)), str(max(values)), unit))
        story.extend([text(f"Measurements: {len(data.readings)}"), table(("Measure", "Average", "Minimum", "Maximum", "Unit"), summary, [width * .28, width * .18, width * .18, width * .18, width * .18])])
    else:
        story.append(text("No measurements in this period."))
    if data.targets is not None:
        target = data.targets
        story.append(text(
            f"Current personal ranges (not historical): systolic {target.systolic_lower}-{target.systolic_upper} mmHg; "
            f"diastolic {target.diastolic_lower}-{target.diastolic_upper} mmHg."
        ))
    story.extend([
        section("Morning and evening measurement sessions"),
        text("Sessions are explicitly assigned by the patient. Averages use only assigned measurements dated within the reporting period; sessions may be incomplete. A session dated outside the period is included if an assigned measurement falls within it."),
        Spacer(1, 4),
    ])
    session_rows = []
    for session in data.sessions:
        readings = session.readings
        average = (
            f"{rounded_average([r.systolic for r in readings])}/{rounded_average([r.diastolic for r in readings])}"
            if readings else "-"
        )
        pulse = str(rounded_average([r.pulse for r in readings])) if readings else "-"
        session_rows.append((display_date(session.session_date), session.period.title(), session.status.replace("_", " ").title(), str(len(readings)), average, pulse))
    if session_rows:
        story.append(table(("Session date", "Session", "Status", "Count", "Avg BP (mmHg)", "Avg pulse (bpm)"), session_rows, [width * .17, width * .15, width * .19, width * .12, width * .19, width * .18]))
    else:
        story.append(text("No sessions in this period."))
    story.extend([
        section("Measurement history graphs"),
        text("Individual measurements, connected in date and time order. Blood pressure is in mmHg; pulse is in bpm."),
        ReadingChart(data.readings, start=data.options.start, end=data.options.end),
        ReadingChart(data.readings, pulse=True, start=data.options.start, end=data.options.end),
    ])
    if data.options.include_medications:
        story.append(section("Medication register"))
        story.append(text("Patient-entered register as currently saved, including archived entries."))
        rows = [(m.name, m.strength or "-", m.schedule or "-",
                 display_date(date.fromisoformat(m.start_date)) if m.start_date else "-",
                 display_date(date.fromisoformat(m.end_date)) if m.end_date else "-",
                 m.status.title()) for m in data.medications]
        story.append(table(("Medication", "Strength", "Schedule", "Start", "End", "Status"), rows, [width * .22, width * .13, width * .19, width * .16, width * .16, width * .14]) if rows else text("No medications recorded."))
    if data.options.include_events:
        story.append(section("Patient-reported medication events"))
        story.append(text("These entries and their notes are patient-reported and unverified. No entry does not imply a missed dose or non-compliance."))
        rows = [(display_date(date.fromisoformat(e.event.event_date)), e.medication_name,
                 e.event.reported_status.replace("_", " ").title(), e.event.actual_time or "-",
                 e.event.notes or "-") for e in data.events]
        story.append(table(("Date", "Medication", "Reported", "Time", "Notes"), rows, [width * .15, width * .23, width * .16, width * .11, width * .35]) if rows else text("No patient-reported events in this period."))
    story.append(section("Detailed measurement history"))
    if data.readings:
        arm, heart = assets / "arm.png", assets / "heart.png"
        if data.options.include_observations:
            legend = Table(
                [[Image(str(arm), width=OBSERVATION_ICON_SIZE, height=OBSERVATION_ICON_SIZE), text("Movement detected"),
                  Image(str(heart), width=OBSERVATION_ICON_SIZE, height=OBSERVATION_ICON_SIZE),
                  text("Irregular heartbeat noted")]],
                colWidths=[24, 132, 24, width - 180], hAlign="LEFT",
            )
            legend.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]))
            story.extend([legend, text("Device indicators are not a diagnosis.")])
        if not data.options.include_notes:
            story.append(text("Measurement notes were not included in this report."))

        def observations(reading):
            if reading.manual:
                return text("Not recorded (manual entry)")
            items = []
            if reading.movement == 1 or reading.heartbeat == 1:
                icons = Table(
                    [[Image(str(arm), width=OBSERVATION_ICON_SIZE, height=OBSERVATION_ICON_SIZE)
                      if reading.movement == 1 else "",
                      Image(str(heart), width=OBSERVATION_ICON_SIZE, height=OBSERVATION_ICON_SIZE)
                      if reading.heartbeat == 1 else ""]],
                    colWidths=[OBSERVATION_ICON_SIZE + 6, OBSERVATION_ICON_SIZE], hAlign="LEFT",
                )
                icons.setStyle(TableStyle([
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]))
                items.append(icons)
            for name, value in (("Movement", reading.movement), ("Heartbeat", reading.heartbeat)):
                if value not in (0, 1):
                    items.append(text(f"Unrecognized {name.lower()} flag: {value}"))
            return items if items else ""

        headers = ["Date and time", "Systolic", "Diastolic", "Pulse"]
        widths = [width * .23, width * .105, width * .115, width * .09]
        if data.options.include_observations:
            headers.append("Observations")
            widths.append(width * .16)
        headers.append("Measurement notes")
        widths.append(width * (.30 if data.options.include_observations else .46))
        rows = []
        for reading in data.readings:
            row = (
                reading.timestamp.strftime("%d/%m/%Y %H:%M:%S") + ("\nManual entry" if reading.manual else ""),
                str(reading.systolic),
                str(reading.diastolic), str(reading.pulse),
            )
            indicator = (observations(reading),) if data.options.include_observations else ()
            rows.append((*row, *indicator, reading.note if data.options.include_notes else ""))
        story.append(table(headers, rows, widths))
    else:
        story.append(text("No measurements in this period."))

    def footer(canvas, doc):
        canvas.setStrokeColor(colors.HexColor("#cadbe5"))
        canvas.line(48, 30, A4[0] - 48, 30)
        canvas.setFont(FONT, BODY_FONT_SIZE)
        canvas.setFillColor(GREY)
        canvas.drawString(48, 19, "Patient-maintained record | Not a clinical assessment")
        canvas.drawRightString(A4[0] - 48, 19, f"Page {doc.page}")

    document.build(story, onFirstPage=footer, onLaterPages=footer)
