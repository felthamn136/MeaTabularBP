"""Render a patient-controlled GP report as a local PDF."""

import math
import os
import unicodedata
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, Image, NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle,
)

from .report_chart import ReadingChart, StatisticsSnapshot
from .home_assessment import assessment_session_label, assessment_warnings, validate_report_assessment
from .report_data import ReportData, validate_report_options
from .statistics_chart import reading_position
from .targets import validate_targets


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


def build_report_pdf(data: ReportData, destination):
    validate_report_options(data.options)
    if data.targets is None:
        raise ValueError("Save your systolic and diastolic ranges in Settings before generating a report.")
    validate_targets(data.targets)
    if data.options.assessment is not None:
        validate_report_assessment(data.options.assessment, data)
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

    document = BaseDocTemplate(
        str(destination), pagesize=A4, leftMargin=48, rightMargin=48, topMargin=36, bottomMargin=40,
        title="Patient-controlled blood pressure report", author="MeaTabularBP",
    )
    def footer(canvas, doc):
        page_width = doc.pageTemplate.pagesize[0]
        canvas.setStrokeColor(colors.HexColor("#cadbe5"))
        canvas.line(48, 30, page_width - 48, 30)
        canvas.setFont(FONT, BODY_FONT_SIZE)
        canvas.setFillColor(GREY)
        canvas.drawString(48, 19, "Patient-maintained record | Not a clinical assessment")
        canvas.drawRightString(page_width - 48, 19, f"Page {doc.page}")

    def page_template(name, size):
        return PageTemplate(
            id=name, pagesize=size, onPage=footer,
            frames=[Frame(48, 40, size[0] - 96, size[1] - 76, id=f"{name}-frame")],
        )

    document.addPageTemplates([page_template("portrait", A4), page_template("landscape", landscape(A4))])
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
    period = f"{display_date(data.options.start)} to {display_date(data.options.end)} (inclusive)"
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
        text("Sessions may be assigned automatically or by the patient. Averages use only assigned measurements dated within the reporting period; sessions may be incomplete. A session dated outside the period is included if an assigned measurement falls within it."),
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
    chart_context = (
        f"Patient: {patient.name} | Date of birth: {display_date(date.fromisoformat(patient.date_of_birth))} | "
        f"Period: {period}"
    )
    daily = data.options.daily_averages or data.options.chart_period == "30 Days"
    chart_items = [
        section("Blood pressure and pulse"),
        text(chart_context),
        text(
            f"Chart display: {data.options.chart_display} | "
            f"{'Daily averages' if daily else 'Individual readings'} | Accessibility: {data.options.palette} | "
            f"Personal ranges {'shown' if data.options.show_ranges else 'hidden'}"
        ),
    ]
    if daily:
        chart_items.append(text(
            "Calendar-day means of chart-filtered readings, plotted at noon. Day 1 is included; "
            "these are not session or assessment averages."
        ))
    chart_items.append(ReadingChart(data))
    available_height = landscape(A4)[1] - 88
    height = sum(
        item.wrap(landscape(A4)[0] - 108, available_height)[1] + item.getSpaceBefore() + item.getSpaceAfter()
        for item in chart_items
    )
    if height > available_height:
        raise ValueError("Patient details are too long to fit on a chart page. Review them in Settings.")

    story.extend([
        NextPageTemplate("landscape"), PageBreak(),
        *chart_items,
        NextPageTemplate("portrait"), PageBreak(),
    ])
    if data.options.include_statistics:
        latest = sorted(data.readings, key=lambda reading: reading.timestamp)[-4:]
        snapshot = tuple((reading.timestamp, reading.systolic, reading.diastolic, reading.pulse) for reading in latest)
        story.extend([
            section("Blood pressure statistics snapshot - information only"),
            text(
                f"Latest {len(latest)} of {len(data.readings)} individual readings in the report period. "
                "The Dashboard session filter does not apply. Numbers and arrows run oldest to latest; "
                "the latest point has a heavier outline."
            ),
            StatisticsSnapshot(snapshot),
        ])
        if latest:
            rows = [
                (str(index), reading.timestamp.strftime("%d/%m/%Y %H:%M:%S"),
                 f"{reading.systolic} / {reading.diastolic}", reading_position(reading.systolic, reading.diastolic))
                for index, reading in enumerate(latest, 1)
            ]
            story.append(table(("#", "Date and time", "Blood pressure (mmHg)", "Range"), rows,
                               [width * .08, width * .32, width * .34, width * .26]))
        else:
            story.append(text("No measurements in this period."))
        story.extend([
            text(
                "Blood Pressure UK chart: purple = both below 90/60; green = reference; yellow = above reference; "
                "red = systolic at least 140 or diastolic at least 90. A low value (systolic below 90 or "
                "diastolic below 60) can appear outside purple."
            ),
            text(
                "The table considers either number and uses the NHS home high threshold of 135/85, which may "
                "fall in yellow. Low+raised and Low+high indicate mixed values; Check indicates invalid pressure "
                "values. This is a general visual guide, not a diagnosis; follow personal clinical advice."
            ),
            text(
                "Sources: Blood Pressure UK, What do the numbers mean? "
                "(bloodpressureuk.org); NHS, High blood pressure (nhs.uk)."
            ),
        ])
    if data.options.assessment is not None:
        assessment = data.options.assessment
        average = assessment.average
        story.extend([
            section("Home-monitoring assessment"),
            text(
                "Patient-selected, descriptive assessment for review by a clinician; not a diagnosis. "
                "Day 1 is excluded from this assessment only. Existing report statistics are unchanged."
            ),
            text(
                f"Period: {display_date(assessment.start)} to {display_date(assessment.end)} (inclusive). "
                f"Reviewed: {assessment.reviewed_at.strftime('%d/%m/%Y %H:%M:%S %z')}."
            ),
            text(
                f"Blood pressure average: {average[0]}/{average[1]} mmHg "
                f"from {len(assessment.included)} included readings." if average is not None else
                "Blood pressure average: unavailable; no confirmed readings remain after excluding day 1."
            ),
            text("Review notes:"),
        ])
        story.extend(text(warning) for warning in assessment_warnings(assessment))
        rows = [
            (reading.timestamp.strftime("%d/%m/%Y %H:%M:%S"), f"{reading.systolic}/{reading.diastolic}",
             assessment_session_label(reading), assessment.disposition(reading))
            for reading in assessment.candidates
        ]
        story.extend([
            section("Assessment readings"),
            table(("Date and time", "BP (mmHg)", "Assigned session", "Assessment"), rows,
                  [width * .28, width * .16, width * .29, width * .27]),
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
            if ((reading.movement_recorded and reading.movement == 1) or
                    (reading.heartbeat_recorded and reading.heartbeat == 1)):
                icons = Table(
                    [[Image(str(arm), width=OBSERVATION_ICON_SIZE, height=OBSERVATION_ICON_SIZE)
                      if reading.movement_recorded and reading.movement == 1 else "",
                      Image(str(heart), width=OBSERVATION_ICON_SIZE, height=OBSERVATION_ICON_SIZE)
                      if reading.heartbeat_recorded and reading.heartbeat == 1 else ""]],
                    colWidths=[OBSERVATION_ICON_SIZE + 6, OBSERVATION_ICON_SIZE], hAlign="LEFT",
                )
                icons.setStyle(TableStyle([
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]))
                items.append(icons)
            for name, value, recorded in (
                ("Movement", reading.movement, reading.movement_recorded),
                ("Heartbeat", reading.heartbeat, reading.heartbeat_recorded),
            ):
                if not recorded:
                    items.append(text(f"{name} not recorded"))
                elif value not in (0, 1):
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
                reading.timestamp.strftime("%d/%m/%Y %H:%M:%S") +
                ("\nManual entry" if reading.manual else "\nCSV import" if reading.imported else ""),
                str(reading.systolic),
                str(reading.diastolic), str(reading.pulse),
            )
            indicator = (observations(reading),) if data.options.include_observations else ()
            rows.append((*row, *indicator, reading.note if data.options.include_notes else ""))
        story.append(table(headers, rows, widths))
    else:
        story.append(text("No measurements in this period."))

    document.build(story)
