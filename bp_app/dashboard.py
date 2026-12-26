"""Dashboard charts and date-range controls."""

import math
import sqlite3
import tkinter as tk
from datetime import date, datetime, time
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from .chart_data import (
    build_chart_data, build_trend_points, chart_ticks, daily_average_data, date_axis_ticks, fit_axis_ticks,
    value_axis_ticks,
)
from .date_picker import format_custom_date
from .targets import validate_targets


NORMAL_PALETTE = ("#db6a00", "#0072b2", "#009b73")
DASHBOARD_NORMAL_PALETTE = ("#0053c6", "#df2525", "#6a2aca")
CHART_PALETTES = {
    "Normal Vision": NORMAL_PALETTE,
    "Protanopia": ("#D55E00", "#0072B2", "#000000"),
    "Deuteranopia": ("#EE6677", "#4477AA", "#228833"),
    "Tritanopia": ("#D95F02", "#7570B3", "#1B9E77"),
    "Dyslexia": NORMAL_PALETTE,
}
DYSLEXIA_BACKGROUND = "#FAF8F5"
DYSLEXIA_TEXT = "#333333"
DYSLEXIA_GRID = "#D1D5DB"
CHART_LINE_WIDTH = 2
LINE_STYLES = ("Straight Lines (Raw)", "Smoothed Trend Line", "Hybrid (Raw Dots + Smooth Line)")
DEFAULT_LINE_STYLE = "Straight Lines (Raw)"
CHART_DISPLAY_MODES = {
    "Individual Measurements": None,
    "Morning Sessions": "morning",
    "Evening Sessions": "evening",
}


class WrappingFrame(ttk.Frame):
    def __init__(self, parent, *, style, gap=7):
        super().__init__(parent, style=style)
        self.items = []
        self.gap = gap
        self.pending_layout = None
        self.bind("<Configure>", self.schedule_layout)
        self.bind("<Destroy>", self.cancel_layout)

    def add(self, widget):
        self.items.append(widget)
        self.schedule_layout()

    def schedule_layout(self, _event=None):
        if self.pending_layout is None:
            self.pending_layout = self.after_idle(self.reflow)

    def cancel_layout(self, event):
        if event.widget is self and self.pending_layout is not None:
            self.after_cancel(self.pending_layout)
            self.pending_layout = None

    def reflow(self):
        self.pending_layout = None
        width = self.winfo_width()
        if width <= 1:
            return
        x = y = row_height = 0
        for widget in self.items:
            if isinstance(widget, ttk.Label):
                widget.configure(wraplength=max(1, width))
            item_width = min(width, widget.winfo_reqwidth())
            item_height = widget.winfo_reqheight()
            if x and x + item_width > width:
                x = 0
                y += row_height + self.gap
                row_height = 0
            widget.place(x=x, y=y, width=item_width, height=item_height)
            x += item_width + self.gap
            row_height = max(row_height, item_height)
        desired = y + row_height
        if int(self.cget("height")) != desired:
            self.configure(height=desired)


def round_chart_value(value):
    return math.floor(value + 0.5) if value >= 0 else math.ceil(value - 0.5)


def smooth_line_coordinates(points):
    widths = [right[0] - left[0] for left, right in zip(points, points[1:])]
    slopes = [(right[1] - left[1]) / width for left, right, width in zip(points, points[1:], widths)]
    tangents = [slopes[0]]
    for index in range(1, len(points) - 1):
        before, after = slopes[index - 1], slopes[index]
        if before * after <= 0:
            tangents.append(0)
        else:
            first = 2 * widths[index] + widths[index - 1]
            second = widths[index] + 2 * widths[index - 1]
            tangents.append((first + second) / (first / before + second / after))
    tangents.append(slopes[-1])

    coordinates = list(points[0])
    for index, (left, right, width, slope) in enumerate(zip(points, points[1:], widths, slopes)):
        # Keep cubic control points between each pair of measurements.
        limit = 3 * abs(slope)
        start = math.copysign(min(abs(tangents[index]), limit), slope)
        end = math.copysign(min(abs(tangents[index + 1]), limit), slope)
        coordinates.extend((
            left[0] + width / 3, left[1] + start * width / 3,
            right[0] - width / 3, right[1] - end * width / 3,
            right[0], right[1],
        ))
    return coordinates


def draw_series_line(canvas, points, color, tag, dashed=False, smooth=True):
    if len(points) < 2:
        return
    curved = smooth and len(points) > 2
    coordinates = smooth_line_coordinates(points) if curved else [value for point in points for value in point]
    canvas.create_line(
        *coordinates, fill=color, width=CHART_LINE_WIDTH, capstyle="round", joinstyle="round",
        smooth="raw" if curved else False, splinesteps=24, dash=(5, 3) if dashed else (), tags=tag,
    )


def draw_charts(
    canvas, width, height, data, palette=NORMAL_PALETTE, distinguish=False, dyslexia=False,
    line_style=DEFAULT_LINE_STYLE, targets=None, empty_message="No readings in this range", chart_kind=None,
    compact_legend=False, date_only_axis=False,
):
    canvas.configure(background=DYSLEXIA_BACKGROUND if dyslexia else "white")
    canvas.delete("all")
    if width < 300 or height < 200:
        return {}
    if line_style not in LINE_STYLES:
        raise ValueError(f"Unrecognized chart line style: {line_style}")
    if chart_kind not in (None, "pressure", "pulse"):
        raise ValueError("Choose a valid chart.")
    text_color = DYSLEXIA_TEXT if dyslexia else "black"
    axis_color = DYSLEXIA_TEXT if dyslexia else "#444444"
    grid_color = DYSLEXIA_GRID if dyslexia else "#e5e5e5"
    point_details = {}
    left, right = 230, width - 25
    days = data.end.toordinal() - data.start.toordinal() + 1
    if date_only_axis:
        ticks = (
            ((datetime.combine(data.start, time(12)), data.start.strftime("%d/%m/%Y")),)
            if days == 1 else date_axis_ticks(data.start, data.end)
        )
    else:
        ticks = chart_ticks(data)
    rotated_labels = not date_only_axis and days in (1, 7, 30)
    label_height = max(
        (int(canvas.tk.call("font", "measure", "TkDefaultFont", label)) for _, label in ticks),
        default=0,
    ) if rotated_labels else 16
    top, bottom = 35, height - max(55, label_height + 35)
    if targets is not None:
        validate_targets(targets)
    gap = max(65, label_height + 40) if chart_kind is None else 0
    available = bottom - top - gap
    if available <= 20:
        canvas.create_text(
            width / 2, max(top + 10, height / 2), text="Enlarge the window to view the charts.",
            width=width - 40, fill=text_color, tags="chart-layout-warning",
        )
        return {}
    pressure_bottom = top + available * 0.62 if chart_kind is None else bottom
    pulse_top = pressure_bottom + gap if chart_kind is None else top
    start = datetime.combine(data.start, time.min)
    end = datetime.combine(data.end, time.max)
    duration = (end - start).total_seconds()

    def x_position(timestamp):
        return left + (right - left) * (timestamp - start).total_seconds() / duration

    def band_fill(colors):
        background = DYSLEXIA_BACKGROUND if dyslexia else "#ffffff"
        channels = []
        for offset in (1, 3, 5):
            base = int(background[offset:offset + 2], 16)
            channels.append(round(base + sum(
                (int(color[offset:offset + 2], 16) - base) * 0.12 for color in colors
            )))
        return "#{:02x}{:02x}{:02x}".format(*channels)

    systolic_color, diastolic_color, pulse_color = palette
    bands = ()
    if targets is not None:
        bands = (
            ("systolic", targets.systolic_lower, targets.systolic_upper, systolic_color, (8, 3)),
            ("diastolic", targets.diastolic_lower, targets.diastolic_upper, diastolic_color, (2, 3)),
        )

    raw_style = line_style == "Straight Lines (Raw)"
    hybrid = line_style == "Hybrid (Raw Dots + Smooth Line)"
    trend_pressure, trend_pulse = build_trend_points(data)
    unsmoothed_pressure = data.pressure if data.daily_averages else data.raw
    unsmoothed_pulse = data.pulse if data.daily_averages else data.raw
    line_pressure = unsmoothed_pressure if raw_style else trend_pressure
    line_pulse = unsmoothed_pulse if raw_style else trend_pulse
    dot_pressure = unsmoothed_pressure if data.daily_averages or raw_style or hybrid else trend_pressure
    dot_pulse = unsmoothed_pulse if data.daily_averages or raw_style or hybrid else trend_pulse
    pressure_values = [
        round_chart_value(value)
        for point in (*line_pressure, *dot_pressure) for value in (point.systolic, point.diastolic)
    ]
    pulse_values = [point.bpm for point in (*line_pulse, *dot_pulse)]

    def axis_ticks(y_top, y_bottom, values, target_bands=()):
        scale_values = values + [value for _, lower, upper, _, _ in target_bands for value in (lower, upper)]
        return value_axis_ticks(scale_values, max(1, int((y_bottom - y_top) // 38) - 1))

    legend_x = 35
    legend_text_x = legend_x + 24
    if compact_legend:
        legend_labels = []
        axis_labels = []
        if chart_kind != "pulse":
            legend_labels.extend(("Systolic", "Diastolic"))
            legend_labels.extend(f"{name.capitalize()} range" for name, *_ in bands)
            axis_labels.extend(f"{value} mmHg" for value in axis_ticks(top, pressure_bottom, pressure_values, bands))
        if chart_kind != "pressure":
            legend_labels.append("Bpm")
            axis_labels.extend(f"{value} bpm" for value in axis_ticks(pulse_top, bottom, pulse_values))
        measure = lambda label: int(canvas.tk.call("font", "measure", "TkDefaultFont", label))
        left = legend_text_x + max(map(measure, legend_labels)) + 10 + max(map(measure, axis_labels)) + 8

    def plot_axes(y_top, y_bottom, title, values, tag, target_bands=()):
        ticks = axis_ticks(y_top, y_bottom, values, target_bands)
        low, high = ticks[0], ticks[-1]
        def y_position(value):
            whole = math.floor(value)
            offset = whole - low + (value - whole)
            return y_bottom - offset * (y_bottom - y_top) / (high - low)

        for name, lower, upper, color, _ in target_bands:
            canvas.create_rectangle(
                left, y_position(upper), right, y_position(lower), fill=band_fill((color,)), outline="",
                tags=("target-band", f"{name}-target-band"),
            )
        if len(target_bands) == 2:
            overlap_lower = max(band[1] for band in target_bands)
            overlap_upper = min(band[2] for band in target_bands)
            if overlap_lower < overlap_upper:
                canvas.create_rectangle(
                    left, y_position(overlap_upper), right, y_position(overlap_lower),
                    fill=band_fill(tuple(band[3] for band in target_bands)), outline="", tags="target-overlap",
                )
        for value in ticks:
            y = y_position(value)
            canvas.create_line(left, y, right, y, fill=grid_color, tags="chart-grid")
            canvas.create_text(
                left - 8, y, text=f"{value} {'mmHg' if tag == 'pressure' else 'bpm'}", anchor="e", fill=axis_color,
                tags=("y-axis-tick", f"{tag}-y-axis-tick"),
            )
        for name, lower, upper, color, dash in target_bands:
            for value in {lower, upper}:
                canvas.create_line(
                    left, y_position(value), right, y_position(value), fill=color, width=1, dash=dash,
                    tags=("target-boundary", f"{name}-target-boundary"),
                )
        canvas.create_rectangle(left, y_top, right, y_bottom, outline=axis_color, tags="chart-axis")
        canvas.create_text(18, (y_top + y_bottom) / 2, text=title, angle=90, fill=text_color)
        if not values:
            canvas.create_text(
                (left + right) / 2, (y_top + y_bottom) / 2, text=empty_message, fill=text_color,
                width=max(1, right - left - 20),
            )
        return y_position

    pressure_y = (
        plot_axes(top, pressure_bottom, "Blood pressure (mmHg)", pressure_values, "pressure", bands)
        if chart_kind != "pulse" else None
    )
    pulse_y = (
        plot_axes(pulse_top, bottom, "Pulse (bpm)", pulse_values, "pulse")
        if chart_kind != "pressure" else None
    )

    def details(pressure, pulse):
        first = format_custom_date(pressure.first_date)
        last = format_custom_date(pressure.last_date)
        dates = f"Date: {first}" if first == last else f"Dates: {first} - {last}"
        kind = f"Average ({pressure.reading_count} readings)" if pressure.reading_count > 1 else "Single reading"
        return (
            f"3-bucket moving average\n{dates}\n{kind}\n"
            f"Blood pressure: {round_chart_value(pressure.systolic)}/{round_chart_value(pressure.diastolic)} mmHg\n"
            f"Bpm: {round_chart_value(pulse.bpm)}"
        )

    if data.daily_averages:
        descriptions = [
            f"Date: {format_custom_date(pressure.first_date)}\n"
            f"Daily average ({pressure.reading_count} "
            f"{'reading' if pressure.reading_count == 1 else 'readings'})\n"
            f"Blood pressure: {round_chart_value(pressure.systolic)}/{round_chart_value(pressure.diastolic)} mmHg\n"
            f"Bpm: {round_chart_value(pulse.bpm)}"
            for pressure, pulse in zip(data.pressure, data.pulse)
        ]
    elif raw_style or hybrid:
        descriptions = [
            f"Date: {format_custom_date(point.timestamp.date())}\n"
            f"Time: {point.timestamp:%H:%M:%S}\nSingle reading\n"
            f"Blood pressure: {round_chart_value(point.systolic)}/{round_chart_value(point.diastolic)} mmHg\n"
            f"Bpm: {round_chart_value(point.bpm)}"
            for point in data.raw
        ]
    else:
        descriptions = [details(pressure, pulse) for pressure, pulse in zip(trend_pressure, trend_pulse)]
    if pressure_y is not None:
        for attribute, color in (("systolic", systolic_color), ("diastolic", diastolic_color)):
            dashed = distinguish and attribute == "diastolic"
            line_coordinates = [
                (x_position(point.timestamp), pressure_y(round_chart_value(getattr(point, attribute))))
                for point in line_pressure
            ]
            dot_coordinates = [
                (x_position(point.timestamp), pressure_y(round_chart_value(getattr(point, attribute))))
                for point in dot_pressure
            ]
            draw_series_line(canvas, line_coordinates, color, f"{attribute}-series", dashed, smooth=not raw_style)
            for (x, y), description in zip(dot_coordinates, descriptions):
                create_marker = canvas.create_rectangle if dashed else canvas.create_oval
                marker = create_marker(
                    x - 3, y - 3, x + 3, y + 3, fill=color, outline=color,
                    tags=(f"{attribute}-series", "daily-point" if data.daily_averages else
                          "raw-point" if raw_style or hybrid else "trend-point"),
                )
                point_details[marker] = description
    if pulse_y is not None:
        line_coordinates = [(x_position(point.timestamp), pulse_y(point.bpm)) for point in line_pulse]
        dot_coordinates = [(x_position(point.timestamp), pulse_y(point.bpm)) for point in dot_pulse]
        draw_series_line(canvas, line_coordinates, pulse_color, "pulse-series", smooth=not raw_style)
        for (x, y), description in zip(dot_coordinates, descriptions):
            marker = canvas.create_oval(
                x - 3, y - 3, x + 3, y + 3, fill=pulse_color, outline=pulse_color,
                tags=("pulse-series", "daily-point" if data.daily_averages else
                      "raw-point" if raw_style or hybrid else "trend-point"),
            )
            point_details[marker] = description

    def legend(y, entries):
        x = legend_x
        for index, (label, color) in enumerate(entries):
            item_y = y + index * 20
            dashed = distinguish and label == "Diastolic"
            tags = f"{label.lower()}-legend-symbol"
            canvas.create_line(
                x, item_y, x + 18, item_y, fill=color, width=CHART_LINE_WIDTH,
                capstyle="round", dash=(5, 3) if dashed else (), tags=tags,
            )
            create_marker = canvas.create_rectangle if dashed else canvas.create_oval
            create_marker(x + 7, item_y - 3, x + 13, item_y + 3, fill=color, outline=color, tags=tags)
            canvas.create_text(x + 24, item_y, text=label, anchor="w", fill=text_color, tags="chart-legend")

    if pressure_y is not None:
        legend(top + 10, (("Systolic", systolic_color), ("Diastolic", diastolic_color)))
        for index, (name, _, _, color, dash) in enumerate(bands):
            y = top + 50 + index * 20
            canvas.create_line(
                legend_x, y, legend_x + 18, y, fill=color, width=1, dash=dash,
                tags=("target-legend-symbol", f"{name}-target-legend"),
            )
            canvas.create_text(
                legend_text_x, y, text=f"{name.capitalize()} range", anchor="w", fill=text_color,
                tags=("chart-legend", "target-legend"),
            )
    if pulse_y is not None:
        legend(pulse_top + 10, (("Bpm", pulse_color),))
    visible_ticks = set(fit_axis_ticks(
        ticks, lambda timestamp, _label: x_position(timestamp),
        lambda label: (
            int(canvas.tk.call("font", "metrics", "TkDefaultFont", "-linespace"))
            if rotated_labels else int(canvas.tk.call("font", "measure", "TkDefaultFont", label))
        ) + 2,
        gap=4 if rotated_labels else 8,
    ))
    axes = tuple(
        (name, axis_bottom) for name, axis_bottom in (("pressure", pressure_bottom), ("pulse", bottom))
        if chart_kind is None or chart_kind == name
    )
    for axis, axis_bottom in axes:
        for timestamp, label in ticks:
            x = x_position(timestamp)
            canvas.create_line(
                x, axis_bottom, x, axis_bottom + 5, fill=axis_color, tags=("chart-axis", f"{axis}-x-axis-mark"),
            )
            if (timestamp, label) in visible_ticks:
                canvas.create_text(
                    x, axis_bottom + 8, text=label, anchor="e" if rotated_labels else "n",
                    angle=90 if rotated_labels else 0, fill=axis_color,
                    tags=("x-axis-tick", f"{axis}-x-axis-tick"),
                )
    axis_title = "Measurement time" if data.start == data.end and not date_only_axis else "Measurement date"
    canvas.create_text((left + right) / 2, height - 12, text=axis_title, fill=text_color)
    return point_details


def draw_dashboard_chart(
    canvas, width, height, data, palette, distinguish=False, dyslexia=False,
    targets=None, empty_message="No readings in this range",
):
    """Draw the dashboard's combined pressure and pulse chart."""
    canvas.configure(background=DYSLEXIA_BACKGROUND if dyslexia else "white")
    canvas.delete("all")
    if width < 300 or height < 200:
        return {}
    if targets is not None:
        validate_targets(targets)
    text_color = DYSLEXIA_TEXT if dyslexia else "#333333"
    grid_color = DYSLEXIA_GRID if dyslexia else "#dce4ec"
    systolic_color, diastolic_color, pulse_color = palette
    dot_pressure = data.pressure if data.daily_averages else data.raw
    dot_pulse = data.pulse if data.daily_averages else data.raw

    bands = ()
    if targets is not None:
        bands = (
            ("systolic", targets.systolic_lower, targets.systolic_upper, systolic_color, (8, 3)),
            ("diastolic", targets.diastolic_lower, targets.diastolic_upper, diastolic_color, (2, 3)),
        )
    pressure_values = [
        round_chart_value(value)
        for point in dot_pressure for value in (point.systolic, point.diastolic)
    ] + [value for _, lower, upper, _, _ in bands for value in (lower, upper)]
    pulse_values = [point.bpm for point in dot_pulse]
    bottom = height - 50
    intervals = max(1, int((bottom - 40) // 38) - 1)
    pressure_ticks = value_axis_ticks(pressure_values, intervals)
    pulse_ticks = value_axis_ticks(pulse_values, intervals)
    if pulse_values:
        step = pulse_ticks[1] - pulse_ticks[0]
        pulse_ticks += (pulse_ticks[-1] + step, pulse_ticks[-1] + 2 * step)
    measure = lambda text: int(canvas.tk.call("font", "measure", "TkDefaultFont", text))
    left = 32 + max(measure(str(value)) for value in pressure_ticks)
    right = width - 32 - max(measure(str(value)) for value in pulse_ticks)
    entries = [("Systolic", systolic_color), ("Diastolic", diastolic_color), ("Pulse", pulse_color)]
    entries += [(f"{name.capitalize()} range", color) for name, _, _, color, _ in bands]
    title = "Blood pressure and pulse"
    title_item = canvas.create_text(8, 16, text=title, anchor="w", fill=text_color,
                                    font=("TkDefaultFont", 10, "bold"), tags="chart-title")
    x, y = max(left, canvas.bbox(title_item)[2] + 16), 16
    legend_positions = []
    for label, color in entries:
        item_width = 23 + measure(label) + 15
        if x + item_width > right:
            x, y = left, y + 20
        legend_positions.append((x, y, label, color))
        x += item_width
    top = y + 20
    if right - left < 100 or bottom - top < 60:
        canvas.delete("all")
        canvas.create_text(
            width / 2, height / 2, text="Enlarge the window to view the chart.",
            width=max(1, width - 20), fill=text_color, tags="chart-layout-warning",
        )
        return {}

    start = datetime.combine(data.start, time.min)
    end = datetime.combine(data.end, time.max)
    duration = (end - start).total_seconds()

    def x_position(timestamp):
        return left + (right - left) * (timestamp - start).total_seconds() / duration

    def y_position(value, ticks):
        low, high = ticks[0], ticks[-1]
        whole = math.floor(value)
        return bottom - (whole - low + (value - whole)) * (bottom - top) / (high - low)

    def band_fill(colors):
        background = DYSLEXIA_BACKGROUND if dyslexia else "#ffffff"
        channels = []
        for offset in (1, 3, 5):
            base = int(background[offset:offset + 2], 16)
            channels.append(round(base + sum(
                (int(color[offset:offset + 2], 16) - base) * 0.12 for color in colors
            )))
        return "#{:02x}{:02x}{:02x}".format(*channels)

    standard_bands = palette == DASHBOARD_NORMAL_PALETTE and not dyslexia
    fills = {"systolic": "#dbeefa", "diastolic": "#def3e3"} if standard_bands else {}
    canvas.create_rectangle(left, top, right, bottom, fill="#fbfcfe" if not dyslexia else DYSLEXIA_BACKGROUND,
                            outline="", tags="plot-background")
    for name, lower, upper, color, _ in bands:
        canvas.create_rectangle(
            left, y_position(upper, pressure_ticks), right, y_position(lower, pressure_ticks),
            fill=fills.get(name, band_fill((color,))), outline="", tags=("target-band", f"{name}-target-band"),
        )
    if len(bands) == 2:
        lower = max(band[1] for band in bands)
        upper = min(band[2] for band in bands)
        if lower < upper:
            canvas.create_rectangle(
                left, y_position(upper, pressure_ticks), right, y_position(lower, pressure_ticks),
                fill=band_fill((systolic_color, diastolic_color)), outline="", tags="target-overlap",
            )
    for name, lower, upper, color, dash in bands:
        for value in {lower, upper}:
            canvas.create_line(
                left, y_position(value, pressure_ticks), right, y_position(value, pressure_ticks),
                fill=color, dash=dash, tags=("target-boundary", f"{name}-target-boundary"),
            )
    for value in pressure_ticks:
        y = y_position(value, pressure_ticks)
        canvas.create_line(left, y, right, y, fill=grid_color, tags="chart-grid")
        canvas.create_text(left - 6, y, text=str(value), anchor="e", fill=text_color,
                           tags=("y-axis-tick", "pressure-y-axis-tick"))
    for value in pulse_ticks:
        canvas.create_text(right + 6, y_position(value, pulse_ticks), text=str(value), anchor="w", fill=text_color,
                           tags=("y-axis-tick", "pulse-y-axis-tick"))
    canvas.create_rectangle(left, top, right, bottom, outline=text_color, tags="chart-axis")
    canvas.create_text(10, (top + bottom) / 2, text="mmHg", angle=90, fill=text_color)
    canvas.create_text(width - 10, (top + bottom) / 2, text="bpm", angle=90, fill=text_color)

    for x, y, label, color in legend_positions:
        symbol = label.lower().replace("pulse", "bpm") + "-legend-symbol"
        if "range" in label:
            name = label.split()[0].lower()
            canvas.create_rectangle(x, y - 5, x + 14, y + 5, fill=fills.get(name, band_fill((color,))),
                                    outline=color, tags=symbol)
        else:
            canvas.create_line(x, y, x + 14, y, fill=color, width=2,
                               dash=(5, 3) if label == "Pulse" else (), tags=symbol)
            shape = canvas.create_rectangle if distinguish and label == "Diastolic" else canvas.create_oval
            shape(x + 4, y - 3, x + 10, y + 3, fill=color, outline=color, tags=symbol)
        canvas.create_text(x + 19, y, text=label, anchor="w", fill=text_color,
                           tags=("chart-legend", "target-legend") if "range" in label else "chart-legend")

    days = (data.end - data.start).days + 1
    if data.daily_averages and days <= 7:
        counts = {point.timestamp.date(): point.reading_count for point in data.pressure}
        ticks = tuple(
            (datetime.combine(day, time(12)), f"{day:%a} {day.day} {day:%b}\n"
             + (f"n={counts[day]}" if counts.get(day) else "No readings"))
            for day in (date.fromordinal(data.start.toordinal() + offset) for offset in range(days))
        )
    else:
        ticks = date_axis_ticks(data.start, data.end)
    visible_ticks = fit_axis_ticks(
        ticks, lambda timestamp, _label: x_position(timestamp),
        lambda label: max(measure(part) for part in label.split("\n")), gap=8,
    )
    for timestamp, label in visible_ticks:
        canvas.create_text(x_position(timestamp), bottom + 8, text=label, anchor="n", justify="center",
                           fill=text_color, tags="x-axis-tick")
    if not dot_pressure:
        canvas.create_text((left + right) / 2, (top + bottom) / 2, text=empty_message,
                           fill=text_color, width=right - left - 10)

    segments = [[]]
    previous = None
    for point in dot_pulse:
        if (data.daily_averages and previous is not None
                and (point.timestamp.date() - previous.date()).days > 1):
            segments.append([])
        segments[-1].append((x_position(point.timestamp), y_position(point.bpm, pulse_ticks)))
        previous = point.timestamp
    for segment in segments:
        draw_series_line(canvas, segment, pulse_color, "pulse-line", dashed=True, smooth=False)

    details = {}
    for pressure, pulse in zip(dot_pressure, dot_pulse):
        x = x_position(pressure.timestamp)
        systolic_y = y_position(round_chart_value(pressure.systolic), pressure_ticks)
        diastolic_y = y_position(round_chart_value(pressure.diastolic), pressure_ticks)
        pulse_y = y_position(pulse.bpm, pulse_ticks)
        canvas.create_line(x, systolic_y, x, diastolic_y, fill=systolic_color, width=2, tags="pressure-pair")
        if data.daily_averages:
            count = pressure.reading_count
            description = (f"Date: {format_custom_date(pressure.first_date)}\n"
                           f"Daily average ({count} {'reading' if count == 1 else 'readings'})")
            point_tag = "daily-point"
        else:
            description = (f"Date: {format_custom_date(pressure.timestamp.date())}\n"
                           f"Time: {pressure.timestamp:%H:%M:%S}\nSingle reading")
            point_tag = "raw-point"
        description += (f"\nBlood pressure: {round_chart_value(pressure.systolic)}/"
                        f"{round_chart_value(pressure.diastolic)} mmHg\nBpm: {round_chart_value(pulse.bpm)}")
        for name, y, color in (("systolic", systolic_y, systolic_color),
                               ("diastolic", diastolic_y, diastolic_color), ("pulse", pulse_y, pulse_color)):
            shape = canvas.create_rectangle if distinguish and name == "diastolic" else canvas.create_oval
            marker = shape(x - 4, y - 4, x + 4, y + 4, fill="white" if name == "pulse" else color,
                           outline=color, width=2, tags=(f"{name}-series", point_tag))
            details[marker] = description
        if data.daily_averages and days <= 7 and right - left >= days * 65:
            for value, y, color, anchor in (
                (pressure.systolic, systolic_y, systolic_color, "s"),
                (pressure.diastolic, diastolic_y, diastolic_color, "n"),
            ):
                label_y = max(top + 12, y - 7) if anchor == "s" else min(bottom - 12, y + 7)
                canvas.create_text(x, label_y, text=str(round_chart_value(value)), anchor=anchor,
                                   fill=text_color if dyslexia else color, tags="pressure-value")
    return details


class Dashboard(ttk.Frame):
    def __init__(
        self, parent, period_options, calendar_icons, open_calendar, load_rows, parse_date, format_date, load_targets,
        load_session_rows, open_sync, open_statistics, open_report, open_manual_entry, open_csv_import, open_assessment,
        open_monitoring_protocol,
    ):
        super().__init__(parent, padding=8, style="Dashboard.TFrame")
        self.load_rows = load_rows
        self.load_session_rows = load_session_rows
        self.load_targets = load_targets
        self.parse_date = parse_date
        self.format_date = format_date
        self.active_period = "7 Days"
        self.active_custom_range = None
        self.active_display_mode = "Individual Measurements"
        self.chart_data = None
        self.chart_error = False
        self.point_details = {}
        self.palette_name = "Normal Vision"
        self.summary_text = tk.StringVar(master=self, value="Select Dashboard to load the charts.")
        self.accessibility_status = tk.StringVar(master=self)
        self.target_status = tk.StringVar(master=self, value="Select Dashboard to load personal ranges.")
        self.show_target_bands = tk.BooleanVar(master=self, value=True)
        self.show_daily_averages = tk.BooleanVar(master=self, value=True)
        self.targets = None

        self.brand_image = None
        self.brand_label = None
        logo_path = Path(__file__).parent / "assets" / "mea_tabula_dashboard.png"
        try:
            with Image.open(logo_path) as source:
                scaled_logo = source.convert("RGBA")
                scaled_logo = scaled_logo.crop(scaled_logo.getbbox())
                scaled_logo.thumbnail((108, 96), Image.Resampling.LANCZOS)
            self.brand_image = ImageTk.PhotoImage(scaled_logo, master=self)
        except (OSError, ValueError, tk.TclError) as exc:
            messagebox.showwarning(
                "Could not load dashboard graphic",
                f"The dashboard graphic could not be displayed: {exc}",
                parent=self.winfo_toplevel(),
            )
        options = ttk.Frame(self, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        options.pack(fill="x")
        filters = WrappingFrame(options, style="DashboardCard.TFrame")
        filters.pack(fill="x")

        period_group = ttk.Frame(filters, style="DashboardCard.TFrame")
        ttk.Label(period_group, text="Period", style="DashboardMuted.TLabel").pack(side="left", padx=(0, 5))
        self.period = ttk.Combobox(period_group, values=period_options, state="readonly", width=14)
        self.period.set(self.active_period)
        self.period.pack(side="left")
        self.period.bind("<<ComboboxSelected>>", self.change_period)
        filters.add(period_group)

        display_group = ttk.Frame(filters, style="DashboardCard.TFrame")
        ttk.Label(display_group, text="Display", style="DashboardMuted.TLabel").pack(side="left", padx=(0, 5))
        self.chart_display = ttk.Combobox(display_group, values=tuple(CHART_DISPLAY_MODES), state="readonly", width=23)
        self.chart_display.set(self.active_display_mode)
        self.chart_display.pack(side="left")
        self.chart_display.bind("<<ComboboxSelected>>", self.change_display_mode)
        filters.add(display_group)

        self.daily_average_checkbox = ttk.Checkbutton(
            filters, text="Daily averages", variable=self.show_daily_averages, style="DashboardCard.TCheckbutton",
            command=self.change_daily_averages,
        )
        filters.add(self.daily_average_checkbox)

        accessibility_group = ttk.Frame(filters, style="DashboardCard.TFrame")
        ttk.Label(accessibility_group, text="Accessibility", style="DashboardMuted.TLabel").pack(side="left", padx=(0, 5))
        self.accessibility = ttk.Combobox(accessibility_group, values=tuple(CHART_PALETTES), state="readonly", width=15)
        self.accessibility.set(self.palette_name)
        self.accessibility.pack(side="left")
        self.accessibility.bind("<<ComboboxSelected>>", self.change_accessibility)
        filters.add(accessibility_group)

        self.target_checkbox = ttk.Checkbutton(
            filters, text="Show personal ranges", variable=self.show_target_bands, style="DashboardCard.TCheckbutton",
            state="disabled", command=self.change_target_bands,
        )
        filters.add(self.target_checkbox)

        self.custom_dates = WrappingFrame(options, style="DashboardCard.TFrame")
        self.from_date = tk.StringVar(master=self)
        self.to_date = tk.StringVar(master=self)
        self.date_controls = []
        for label, variable in (("From", self.from_date), ("To", self.to_date)):
            group = ttk.Frame(self.custom_dates, style="DashboardCard.TFrame")
            ttk.Label(group, text=f"{label} (DD/MM/YYYY):", style="DashboardMuted.TLabel").pack(side="left", padx=(0, 5))
            entry = ttk.Entry(group, textvariable=variable, width=12, state="disabled")
            entry.pack(side="left", padx=(0, 5))
            button = ttk.Button(
                group, text=f"Choose {label} date", image=(calendar_icons[0], "disabled", calendar_icons[1]),
                compound="image", width=3, state="disabled",
            )
            button.configure(command=lambda value=variable, anchor=button: open_calendar(value, anchor))
            button.pack(side="left")
            self.date_controls.extend((entry, button))
            self.custom_dates.add(group)
        self.apply_button = ttk.Button(self.custom_dates, text="Apply", state="disabled", command=self.apply_custom_range)
        self.custom_dates.add(self.apply_button)

        actions = WrappingFrame(self, style="Dashboard.TFrame", gap=8)
        actions.pack(fill="x", pady=6)
        self.sync_button = ttk.Button(actions, text="Synchronise", command=open_sync, style="DashboardPrimary.TButton")
        self.manual_entry_button = ttk.Button(actions, text="Manual Entry", command=open_manual_entry, style="Dashboard.TButton")
        self.statistics_button = ttk.Button(actions, text="Measurement Statistics", command=open_statistics, style="Dashboard.TButton")
        self.import_csv_button = ttk.Button(actions, text="Import CSV", command=open_csv_import, style="Dashboard.TButton")
        self.refresh_button = ttk.Button(actions, text="Refresh", command=self.refresh, style="Dashboard.TButton")
        self.report_button = ttk.Button(actions, text="Generate GP Report", command=open_report, style="Dashboard.TButton")
        self.assessment_button = ttk.Button(actions, text="Home Monitoring Assessment", command=open_assessment,
                                            style="Dashboard.TButton")
        self.monitoring_protocol_button = ttk.Button(
            actions, text="Prompted BP Protocol", command=open_monitoring_protocol, style="Dashboard.TButton",
        )
        for button in (self.sync_button, self.manual_entry_button, self.statistics_button, self.import_csv_button,
                       self.refresh_button, self.report_button, self.assessment_button, self.monitoring_protocol_button):
            actions.add(button)

        summary = ttk.Frame(self, padding=(8, 5), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        summary.pack(fill="x", pady=(0, 6))
        summary_row = WrappingFrame(summary, style="DashboardCard.TFrame")
        summary_row.pack(fill="x")
        summary_row.add(ttk.Label(summary_row, text="SUMMARY", style="DashboardMuted.TLabel"))
        summary_row.add(ttk.Label(summary_row, textvariable=self.summary_text, style="DashboardCard.TLabel"))
        summary_row.add(ttk.Label(summary_row, textvariable=self.target_status, style="DashboardMuted.TLabel"))
        summary_row.add(ttk.Label(summary_row, textvariable=self.accessibility_status, style="DashboardCard.TLabel"))
        for variable in (self.summary_text, self.target_status, self.accessibility_status):
            variable.trace_add("write", lambda *_args: summary_row.schedule_layout())

        chart_card = ttk.Frame(self, padding=2, style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        chart_card.pack(fill="both", expand=True)
        self.chart = tk.Canvas(chart_card, background="white", highlightthickness=0)
        self.chart._preserve_appearance = True
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", self.redraw)
        self.chart.bind("<Motion>", self.show_point_details)
        self.chart.bind("<Leave>", self.hide_point_details)

    def set_custom_controls(self, enabled):
        state = "normal" if enabled else "disabled"
        for control in (*self.date_controls, self.apply_button):
            control.configure(state=state)
        if enabled:
            if not self.custom_dates.winfo_manager():
                self.custom_dates.pack(fill="x", pady=(6, 0))
            self.custom_dates.schedule_layout()
        else:
            self.custom_dates.pack_forget()

    def refresh_targets(self):
        try:
            targets = self.load_targets()
            if targets is not None:
                validate_targets(targets)
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError) as exc:
            self.targets = None
            self.target_checkbox.configure(state="disabled")
            self.target_status.set("Could not load ranges; bands are unavailable.")
            messagebox.showerror("Could not load personal ranges", str(exc), parent=self.winfo_toplevel())
            self.redraw()
            return False
        self.targets = targets
        if targets is None:
            self.target_checkbox.configure(state="disabled")
            self.target_status.set("Save personal ranges in Settings to use these bands.")
        else:
            self.target_checkbox.configure(state="normal")
            self.update_target_status()
        return True

    def update_target_status(self):
        if self.targets is None:
            return
        if self.show_target_bands.get():
            targets = self.targets
            self.target_status.set(
                f"Current ranges: systolic {targets.systolic_lower}-{targets.systolic_upper}, "
                f"diastolic {targets.diastolic_lower}-{targets.diastolic_upper} mmHg (entire date range)."
            )
        else:
            self.target_status.set("Current ranges apply across the entire date range when shown.")

    def change_target_bands(self):
        if self.show_target_bands.get() and not self.refresh_targets():
            return
        self.update_target_status()
        self.redraw()

    def change_accessibility(self, _event):
        selected = self.accessibility.get()
        if selected not in CHART_PALETTES:
            self.accessibility.set(self.palette_name)
            self.accessibility_status.set("Unrecognized accessibility option.")
            return
        self.palette_name = selected
        self.accessibility_status.set("")
        self.redraw()

    def change_daily_averages(self):
        self.update_summary()
        self.redraw()

    def change_display_mode(self, _event):
        requested = self.chart_display.get()
        if not self.show_range(self.active_period, self.active_custom_range, requested):
            self.chart_display.set(self.active_display_mode)

    def change_period(self, _event):
        requested = self.period.get()
        self.set_custom_controls(requested == "Custom")
        if requested != "Custom" and not self.show_range(requested):
            self.period.set(self.active_period)
            self.set_custom_controls(self.active_period == "Custom")

    def apply_custom_range(self):
        try:
            start = self.parse_date(self.from_date.get())
            end = self.parse_date(self.to_date.get())
            if start > end:
                raise ValueError("The From date must be on or before the To date.")
        except ValueError as exc:
            messagebox.showerror("Invalid date range", str(exc), parent=self.winfo_toplevel())
            return
        self.show_range("Custom", (start, end))

    def show_range(self, period, custom_range=None, display_mode=None):
        try:
            mode = self.active_display_mode if display_mode is None else display_mode
            if mode not in CHART_DISPLAY_MODES:
                raise ValueError("Choose a valid chart display mode.")
            session_period = CHART_DISPLAY_MODES[mode]
            rows = self.load_rows() if session_period is None else self.load_session_rows(session_period)
            data = build_chart_data(rows, period, custom_range)
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError) as exc:
            self.chart_error = True
            self.summary_text.set("Could not update chart; any previous chart may be out of date.")
            messagebox.showerror("Could not display dashboard chart", str(exc), parent=self.winfo_toplevel())
            return False
        self.active_period = period
        self.active_custom_range = custom_range
        self.active_display_mode = mode
        self.chart_data = data
        self.chart_error = False
        self.update_summary()
        self.redraw()
        return True

    def update_summary(self):
        if self.chart_data is None or self.chart_error:
            return
        data = self.chart_data
        if self.show_daily_averages.get() or data.daily_averages:
            description = "daily averages"
        else:
            description = "individual readings"
        self.summary_text.set(
            f"Display: {self.active_display_mode}  |  "
            f"Range: {self.format_date(data.start)} - {self.format_date(data.end)}  |  "
            f"Readings shown: {data.reading_count} of {data.total}  |  "
            f"{description}"
        )

    def refresh(self):
        self.refresh_targets()
        self.redraw()
        self.show_range(self.active_period, self.active_custom_range)

    def redraw(self, _event=None):
        dyslexia = self.palette_name == "Dyslexia"
        if self.chart_data is not None:
            session_period = CHART_DISPLAY_MODES[self.active_display_mode]
            empty_message = (
                f"No readings assigned to {session_period} sessions in this range"
                if session_period is not None else "No readings in this range"
            )
            data = daily_average_data(self.chart_data) if self.show_daily_averages.get() else self.chart_data
            palette = DASHBOARD_NORMAL_PALETTE if self.palette_name == "Normal Vision" else CHART_PALETTES[self.palette_name]
            self.point_details = draw_dashboard_chart(
                self.chart, self.chart.winfo_width(), self.chart.winfo_height(), data, palette,
                self.palette_name in ("Protanopia", "Deuteranopia", "Tritanopia"), dyslexia,
                self.targets if self.show_target_bands.get() else None,
                empty_message,
            )
        else:
            self.chart.configure(background=DYSLEXIA_BACKGROUND if dyslexia else "white")

    def show_point_details(self, event):
        self.hide_point_details()
        items = self.chart.find_overlapping(event.x - 6, event.y - 6, event.x + 6, event.y + 6)
        description = next((self.point_details[item] for item in reversed(items) if item in self.point_details), None)
        if description is None:
            return
        dyslexia = self.palette_name == "Dyslexia"
        text = self.chart.create_text(
            0, 0, text=description, anchor="nw", justify="left",
            fill=DYSLEXIA_TEXT if dyslexia else "#111111", tags="point-tooltip",
        )
        bounds = self.chart.bbox(text)
        width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
        x = max(4, min(event.x + 12, self.chart.winfo_width() - width - 8))
        y = max(4, min(event.y + 12, self.chart.winfo_height() - height - 8))
        self.chart.coords(text, x, y)
        bounds = self.chart.bbox(text)
        background = self.chart.create_rectangle(
            bounds[0] - 4, bounds[1] - 4, bounds[2] + 4, bounds[3] + 4,
            fill="#FFF4E5" if dyslexia else "#ffffe1",
            outline=DYSLEXIA_TEXT if dyslexia else "#777777", tags="point-tooltip",
        )
        self.chart.tag_lower(background, text)

    def hide_point_details(self, _event=None):
        self.chart.delete("point-tooltip")
