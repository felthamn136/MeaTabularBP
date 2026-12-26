"""Render the dashboard's chart drawing commands into a PDF."""

import math

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Flowable

from .chart_data import build_chart_data, daily_average_data
from .dashboard import CHART_DISPLAY_MODES, CHART_PALETTES, DASHBOARD_NORMAL_PALETTE, draw_dashboard_chart
from .manual_entry import database_timestamp
from .statistics_chart import StatisticsChartRenderer


class PDFChartCanvas:
    def __init__(self, canvas, width, height, font, font_size):
        self.canvas = canvas
        self.width = width
        self.height = height
        self.font = font
        self.font_size = font_size
        self.tk = self
        self.next_id = 0
        self.bounds = {}
        self.pending_text = {}

    def font_details(self, specification):
        if isinstance(specification, (tuple, list)) and len(specification) >= 2:
            font = self.font + "Bold" if "bold" in specification[2:] else self.font
            return font, abs(int(specification[1]))
        return self.font, self.font_size

    def call(self, _command, action, font, value):
        font_name, font_size = self.font_details(font)
        if action == "measure":
            return round(pdfmetrics.stringWidth(value, font_name, font_size))
        if action == "metrics" and value == "-linespace":
            ascent, descent = pdfmetrics.getAscentDescent(font_name, font_size)
            return math.ceil(ascent - descent)
        raise ValueError("Unsupported chart font measurement.")

    def configure(self, background):
        self.canvas.setFillColor(colors.toColor(background))
        self.canvas.rect(0, 0, self.width, self.height, stroke=0, fill=1)

    def delete(self, tag):
        if tag == "all":
            self.bounds.clear()
            self.pending_text.clear()
        elif isinstance(tag, int):
            self.bounds.pop(tag, None)
            self.pending_text.pop(tag, None)

    def bbox(self, item):
        return self.bounds[item]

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
        if options.get("arrow") == "last" and len(points) > 1:
            x1, y1 = points[-2]
            x2, y2 = points[-1]
            distance = math.hypot(x2 - x1, y2 - y1)
            if distance:
                dx, dy = (x2 - x1) / distance, (y2 - y1) / distance
                length, _, half_width = options.get("arrowshape", (8, 10, 4))
                arrow = canvas.beginPath()
                arrow.moveTo(x2, self.height - y2)
                arrow.lineTo(x2 - length * dx + half_width * dy,
                             self.height - (y2 - length * dy - half_width * dx))
                arrow.lineTo(x2 - length * dx - half_width * dy,
                             self.height - (y2 - length * dy + half_width * dx))
                arrow.close()
                canvas.setFillColor(colors.toColor(options.get("fill", "black")))
                canvas.drawPath(arrow, stroke=0, fill=1)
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
            canvas.setLineWidth(options.get("width", 1))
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
            canvas.setLineWidth(options.get("width", 1))
        canvas.ellipse(x1, self.height - y2, x2, self.height - y1, stroke=int(bool(outline)), fill=int(bool(fill)))
        canvas.restoreState()
        return self.item_id()

    def create_text(self, x, y, **options):
        text = str(options.get("text", ""))
        anchor = options.get("anchor", "center")
        font, font_size = self.font_details(options.get("font"))
        lines = text.split("\n")
        widths = [pdfmetrics.stringWidth(line, font, font_size) for line in lines]
        width = max(widths, default=0)
        line_height = font_size * 1.2
        height = line_height * len(lines)
        horizontal = -width if anchor.endswith("e") else 0 if anchor.endswith("w") else -width / 2
        top = 0 if anchor.startswith("n") else height if anchor.startswith("s") else height / 2
        item = self.item_id()
        self.bounds[item] = (x + horizontal, y - top, x + horizontal + width, y - top + height)
        if "zone-label" in options.get("tags", ()):
            self.pending_text[item] = (x, y, options)
            return item
        self.paint_text(x, y, options, font, font_size, lines, widths, width, horizontal, top, line_height)
        return item

    def paint_text(self, x, y, options, font, font_size, lines, widths, width, horizontal, top, line_height):
        canvas = self.canvas
        canvas.saveState()
        canvas.setFont(font, font_size)
        canvas.setFillColor(colors.toColor(options.get("fill", "black")))
        canvas.translate(x, self.height - y)
        canvas.rotate(options.get("angle", 0))
        justify = options.get("justify", "left")
        for index, (line, line_width) in enumerate(zip(lines, widths)):
            offset = 0 if justify == "left" else width - line_width if justify == "right" else (width - line_width) / 2
            canvas.drawString(horizontal + offset, top - font_size - index * line_height, line)
        canvas.restoreState()

    def flush_text(self):
        pending = tuple(self.pending_text.values())
        self.pending_text.clear()
        for x, y, options in pending:
            options = {**options, "tags": ()}
            self.create_text(x, y, **options)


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
    def __init__(self, data, font="ReportArial", font_size=9):
        super().__init__()
        self.data = data
        self.font = font
        self.font_size = font_size
        self.width = landscape(A4)[0] - 108
        self.height = 420

    def draw(self):
        options = self.data.options
        session = CHART_DISPLAY_MODES[options.chart_display]
        empty = f"No readings assigned to {session} sessions in this range" if session else "No readings in this range"
        adapter = PDFChartCanvas(self.canv, self.width, self.height, self.font, self.font_size)
        palette = DASHBOARD_NORMAL_PALETTE if options.palette == "Normal Vision" else CHART_PALETTES[options.palette]
        draw_dashboard_chart(
            adapter, self.width, self.height, report_chart_data(self.data, daily_averages=options.daily_averages),
            palette,
            options.palette in ("Protanopia", "Deuteranopia", "Tritanopia"), options.palette == "Dyslexia",
            self.data.targets if options.show_ranges else None, empty,
        )


class PDFStatisticsCanvas(PDFChartCanvas, StatisticsChartRenderer):
    def __init__(self, canvas, width, height, font, font_size, readings):
        super().__init__(canvas, width, height, font, font_size)
        self.readings = readings

    def winfo_width(self):
        return self.width

    def winfo_height(self):
        return self.height


class StatisticsSnapshot(Flowable):
    def __init__(self, readings, font="ReportArial", font_size=9):
        super().__init__()
        self.readings = readings
        self.font = font
        self.font_size = font_size
        self.width = A4[0] - 108
        self.height = 330

    def draw(self):
        adapter = PDFStatisticsCanvas(self.canv, self.width, self.height, self.font, self.font_size, self.readings)
        adapter.redraw()
        if adapter.axes is None:
            adapter.create_text(
                self.width / 2, self.height / 2,
                text="Snapshot cannot be displayed at this scale. See the reading table.",
                fill="#203550",
            )
        adapter.flush_text()
