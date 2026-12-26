"""Render the dashboard's chart drawing commands into a PDF."""

import math

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Flowable

from .chart_data import build_chart_data, daily_average_data
from .dashboard import CHART_DISPLAY_MODES, CHART_PALETTES, draw_charts
from .manual_entry import database_timestamp


class PDFChartCanvas:
    def __init__(self, canvas, width, height, font, font_size):
        self.canvas = canvas
        self.width = width
        self.height = height
        self.font = font
        self.font_size = font_size
        self.tk = self
        self.next_id = 0

    def call(self, _command, action, _font, value):
        if action == "measure":
            return round(pdfmetrics.stringWidth(value, self.font, self.font_size))
        if action == "metrics" and value == "-linespace":
            ascent, descent = pdfmetrics.getAscentDescent(self.font, self.font_size)
            return math.ceil(ascent - descent)
        raise ValueError("Unsupported chart font measurement.")

    def configure(self, background):
        self.canvas.setFillColor(colors.toColor(background))
        self.canvas.rect(0, 0, self.width, self.height, stroke=0, fill=1)

    def delete(self, _tag):
        pass

    def item_id(self):
        self.next_id += 1
        return self.next_id

    def create_line(self, *coordinates, **options):
        canvas = self.canvas
        canvas.saveState()
        canvas.setStrokeColor(colors.toColor(options.get("fill", "black")))
        canvas.setLineWidth(options.get("width", 1))
        canvas.setLineCap(1 if options.get("capstyle") == "round" else 0)
        if options.get("dash"):
            canvas.setDash(options["dash"])
        points = list(zip(coordinates[::2], coordinates[1::2]))
        path = canvas.beginPath()
        path.moveTo(points[0][0], self.height - points[0][1])
        if options.get("smooth") == "raw":
            for index in range(1, len(points), 3):
                first, second, end = points[index:index + 3]
                path.curveTo(first[0], self.height - first[1], second[0], self.height - second[1],
                             end[0], self.height - end[1])
        else:
            for x, y in points[1:]:
                path.lineTo(x, self.height - y)
        canvas.drawPath(path)
        canvas.restoreState()
        return self.item_id()

    def create_rectangle(self, x1, y1, x2, y2, **options):
        canvas = self.canvas
        canvas.saveState()
        fill, outline = options.get("fill", ""), options.get("outline", "black")
        if fill:
            canvas.setFillColor(colors.toColor(fill))
        if outline:
            canvas.setStrokeColor(colors.toColor(outline))
        canvas.rect(x1, self.height - y2, x2 - x1, y2 - y1, stroke=int(bool(outline)), fill=int(bool(fill)))
        canvas.restoreState()
        return self.item_id()

    def create_oval(self, x1, y1, x2, y2, **options):
        canvas = self.canvas
        canvas.saveState()
        fill, outline = options.get("fill", ""), options.get("outline", "black")
        if fill:
            canvas.setFillColor(colors.toColor(fill))
        if outline:
            canvas.setStrokeColor(colors.toColor(outline))
        canvas.ellipse(x1, self.height - y2, x2, self.height - y1, stroke=int(bool(outline)), fill=int(bool(fill)))
        canvas.restoreState()
        return self.item_id()

    def create_text(self, x, y, **options):
        canvas = self.canvas
        text = options.get("text", "")
        anchor = options.get("anchor", "center")
        width = pdfmetrics.stringWidth(text, self.font, self.font_size)
        canvas.saveState()
        canvas.setFont(self.font, self.font_size)
        canvas.setFillColor(colors.toColor(options.get("fill", "black")))
        canvas.translate(x, self.height - y)
        canvas.rotate(options.get("angle", 0))
        horizontal = -width if anchor.endswith("e") else 0 if anchor.endswith("w") else -width / 2
        vertical = -self.font_size if anchor.startswith("n") else -self.font_size * 0.35
        canvas.drawString(horizontal, vertical, text)
        canvas.restoreState()
        return self.item_id()


def report_chart_data(data, *, daily_averages=False):
    options = data.options
    session_period = CHART_DISPLAY_MODES[options.chart_display]
    sessions = {session.session_id: session.period for session in data.sessions}
    readings = (
        reading for reading in data.readings
        if session_period is None or sessions.get(reading.session_id) == session_period
    )
    rows = [
        (database_timestamp(reading.timestamp), reading.systolic, reading.diastolic, reading.pulse)
        for reading in readings
    ]
    chart = build_chart_data(rows, options.chart_period, (options.start, options.end), today=options.end)
    if not daily_averages:
        return chart
    return daily_average_data(chart)


class ReadingChart(Flowable):
    def __init__(self, data, pulse=False, font="ReportArial", font_size=9, *, daily_averages=False):
        super().__init__()
        self.data = data
        self.pulse = pulse
        self.font = font
        self.font_size = font_size
        self.daily_averages = daily_averages
        self.width = landscape(A4)[0] - 108
        self.height = 420

    def draw(self):
        options = self.data.options
        session = CHART_DISPLAY_MODES[options.chart_display]
        empty = f"No readings assigned to {session} sessions in this range" if session else "No readings in this range"
        adapter = PDFChartCanvas(self.canv, self.width, self.height, self.font, self.font_size)
        draw_charts(
            adapter, self.width, self.height, report_chart_data(self.data, daily_averages=self.daily_averages),
            CHART_PALETTES[options.palette],
            options.palette in ("Protanopia", "Deuteranopia", "Tritanopia"), options.palette == "Dyslexia",
            "Straight Lines (Raw)" if self.daily_averages else options.line_style,
            self.data.targets, empty, "pulse" if self.pulse else "pressure",
            compact_legend=True, date_only_axis=self.daily_averages,
        )
