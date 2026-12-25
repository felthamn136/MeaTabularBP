"""Dashboard charts and date-range controls."""

import math
import sqlite3
import tkinter as tk
from datetime import datetime, time
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from .branding import create_brand_label
from .chart_data import build_chart_data, build_trend_points, chart_ticks, fit_axis_ticks, value_axis_ticks
from .date_picker import format_custom_date
from .targets import validate_targets


NORMAL_PALETTE = ("#db6a00", "#0072b2", "#009b73")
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
    ticks = chart_ticks(data)
    days = data.end.toordinal() - data.start.toordinal() + 1
    rotated_labels = days in (1, 7, 30)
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

    def plot_axes(y_top, y_bottom, title, values, tag, target_bands=()):
        scale_values = values + [value for _, lower, upper, _, _ in target_bands for value in (lower, upper)]
        ticks = value_axis_ticks(scale_values, max(1, int((y_bottom - y_top) // 38) - 1))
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
    pressure_y = (
        plot_axes(top, pressure_bottom, "Blood pressure (mmHg)", pressure_values, "pressure", bands)
        if chart_kind != "pulse" else None
    )
    pulse_y = (
        plot_axes(pulse_top, bottom, "Pulse (bpm)", [point.bpm for point in (*line_pulse, *dot_pulse)], "pulse")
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
        x = 35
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
                35, y, 53, y, fill=color, width=1, dash=dash,
                tags=("target-legend-symbol", f"{name}-target-legend"),
            )
            canvas.create_text(
                59, y, text=f"{name.capitalize()} range", anchor="w", fill=text_color,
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
    axis_title = "Measurement time" if data.start == data.end else "Measurement date"
    canvas.create_text((left + right) / 2, height - 12, text=axis_title, fill=text_color)
    return point_details


class Dashboard(ttk.Frame):
    def __init__(
        self, parent, period_options, calendar_icons, open_calendar, load_rows, parse_date, format_date, load_targets,
        load_session_rows, open_sync, open_statistics, open_report, open_manual_entry, open_csv_import, open_assessment,
        open_monitoring_protocol,
    ):
        super().__init__(parent, padding=8)
        self.load_rows = load_rows
        self.load_session_rows = load_session_rows
        self.load_targets = load_targets
        self.parse_date = parse_date
        self.format_date = format_date
        self.active_period = "24 Hrs"
        self.active_custom_range = None
        self.active_display_mode = "Individual Measurements"
        self.chart_data = None
        self.chart_error = False
        self.point_details = {}
        self.palette_name = "Normal Vision"
        self.line_style_name = DEFAULT_LINE_STYLE
        self.summary_text = tk.StringVar(master=self, value="Select Dashboard to load the charts.")
        self.accessibility_status = tk.StringVar(master=self)
        self.target_status = tk.StringVar(master=self, value="Select Dashboard to load personal ranges.")
        self.show_target_bands = tk.BooleanVar(master=self, value=True)
        self.targets = None

        header = ttk.Frame(self)
        header.pack(fill="x")
        header.columnconfigure(0, weight=1)
        header.rowconfigure(0, weight=1)
        controls = ttk.Frame(header)
        controls.grid(row=0, column=0, sticky="nsew")
        target_options = ttk.Frame(controls)
        target_options.pack(fill="x")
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
        else:
            self.brand_label = create_brand_label(header, self.brand_image)
            self.brand_label.grid(row=0, column=1, sticky="se", padx=(8, 0))
        self.target_checkbox = ttk.Checkbutton(
            target_options, text="Show personal blood pressure ranges", variable=self.show_target_bands,
            state="disabled", command=self.change_target_bands,
        )
        self.target_checkbox.pack(side="left")
        ttk.Label(target_options, textvariable=self.target_status).pack(side="left", padx=(12, 0))
        chart_options = ttk.Frame(controls)
        chart_options.pack(side="bottom", fill="x", pady=(4, 0))
        ttk.Label(chart_options, text="Chart display:").grid(row=0, column=0, sticky="w")
        self.chart_display = ttk.Combobox(
            chart_options, values=tuple(CHART_DISPLAY_MODES),
            state="readonly", width=25,
        )
        self.chart_display.set(self.active_display_mode)
        self.chart_display.grid(row=1, column=0, sticky="w", padx=(0, 16))
        self.chart_display.bind("<<ComboboxSelected>>", self.change_display_mode)
        ttk.Label(chart_options, text="Accessibility:").grid(row=0, column=1, sticky="w")
        self.accessibility = ttk.Combobox(
            chart_options, values=tuple(CHART_PALETTES), state="readonly", width=20
        )
        self.accessibility.set(self.palette_name)
        self.accessibility.grid(row=1, column=1, sticky="w", padx=(0, 16))
        self.accessibility.bind("<<ComboboxSelected>>", self.change_accessibility)
        ttk.Label(chart_options, text="Chart line style:").grid(row=0, column=2, sticky="w")
        self.line_style = ttk.Combobox(chart_options, values=LINE_STYLES, state="readonly", width=31)
        self.line_style.set(self.line_style_name)
        self.line_style.grid(row=1, column=2, sticky="w")
        self.line_style.bind("<<ComboboxSelected>>", self.change_line_style)
        ttk.Label(chart_options, textvariable=self.accessibility_status).grid(row=0, column=3, sticky="w", padx=(8, 0))

        dates = ttk.LabelFrame(self, text="Chart date range", padding=8)
        dates.pack(fill="x", pady=(10, 0))
        ttk.Label(dates, text="Period:").pack(side="left", padx=(0, 5))
        self.period = ttk.Combobox(dates, values=period_options, state="readonly", width=18)
        self.period.set(self.active_period)
        self.period.pack(side="left", padx=(0, 10))
        self.from_date = tk.StringVar(master=self)
        self.to_date = tk.StringVar(master=self)
        self.date_controls = []
        for label, variable in (("From", self.from_date), ("To", self.to_date)):
            ttk.Label(dates, text=f"{label} (DD/MM/YYYY):").pack(side="left", padx=(0, 5))
            entry = ttk.Entry(dates, textvariable=variable, width=12, state="disabled")
            entry.pack(side="left", padx=(0, 8))
            button = ttk.Button(
                dates, text=f"Choose {label} date", image=(calendar_icons[0], "disabled", calendar_icons[1]),
                compound="image", width=3, state="disabled",
                command=lambda value=variable: open_calendar(value),
            )
            button.pack(side="left", padx=(0, 8))
            self.date_controls.extend((entry, button))
        self.apply_button = ttk.Button(dates, text="Apply", state="disabled", command=self.apply_custom_range)
        self.apply_button.pack(side="left")
        self.period.bind("<<ComboboxSelected>>", self.change_period)

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=8)
        self.sync_button = ttk.Button(actions, text="Synchronise", command=open_sync)
        self.sync_button.pack(side="left", padx=(0, 8))
        self.manual_entry_button = ttk.Button(actions, text="Manual Entry", command=open_manual_entry)
        self.manual_entry_button.pack(side="left", padx=(0, 8))
        self.statistics_button = ttk.Button(actions, text="Measurement Statistics", command=open_statistics)
        self.statistics_button.pack(side="left", padx=(0, 8))
        self.import_csv_button = ttk.Button(actions, text="Import CSV", command=open_csv_import)
        self.import_csv_button.pack(side="left", padx=(0, 8))
        self.refresh_button = ttk.Button(actions, text="Refresh", command=self.refresh)
        self.refresh_button.pack(side="left", padx=(0, 8))
        self.report_button = ttk.Button(actions, text="Generate GP Report", command=open_report)
        self.report_button.pack(side="left")
        monitoring_actions = ttk.Frame(self)
        monitoring_actions.pack(fill="x", pady=(0, 8))
        self.assessment_button = ttk.Button(monitoring_actions, text="Home Monitoring Assessment", command=open_assessment)
        self.assessment_button.pack(side="left", padx=(0, 8))
        self.monitoring_protocol_button = ttk.Button(
            monitoring_actions, text="Prompted BP Protocol", command=open_monitoring_protocol,
        )
        self.monitoring_protocol_button.pack(side="left")
        summary = ttk.LabelFrame(self, text="Measurement summary", padding=8)
        summary.pack(fill="x", pady=(0, 12))
        ttk.Label(summary, textvariable=self.summary_text).pack(anchor="w")
        self.chart = tk.Canvas(self, background="white", highlightthickness=0)
        self.chart._preserve_appearance = True
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", self.redraw)
        self.chart.bind("<Motion>", self.show_point_details)
        self.chart.bind("<Leave>", self.hide_point_details)

    def set_custom_controls(self, enabled):
        state = "normal" if enabled else "disabled"
        for control in (*self.date_controls, self.apply_button):
            control.configure(state=state)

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

    def change_line_style(self, _event):
        selected = self.line_style.get()
        if selected not in LINE_STYLES:
            self.line_style.set(self.line_style_name)
            self.accessibility_status.set("Unrecognized chart line style.")
            return
        self.line_style_name = selected
        self.accessibility_status.set("")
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
        if data.daily_averages:
            descriptions = {
                "Straight Lines (Raw)": "Lines and dots: daily averages.",
                "Smoothed Trend Line": "Dots: daily averages; line: 3-day moving average of readings.",
                "Hybrid (Raw Dots + Smooth Line)": "Dots: daily averages; line: 3-day moving average of readings.",
            }
        else:
            descriptions = {
                "Straight Lines (Raw)": "Lines and dots: individual readings.",
                "Smoothed Trend Line": "3-bucket moving average; individual spikes may be hidden.",
                "Hybrid (Raw Dots + Smooth Line)": "Dots: individual readings; line: 3-bucket moving average.",
            }
        self.summary_text.set(
            f"Display: {self.active_display_mode}  |  "
            f"Range: {self.format_date(data.start)} - {self.format_date(data.end)}  |  "
            f"Readings shown: {data.reading_count} of {data.total}  |  "
            f"{descriptions[self.line_style_name]}"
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
            self.point_details = draw_charts(
                self.chart, self.chart.winfo_width(), self.chart.winfo_height(), self.chart_data,
                CHART_PALETTES[self.palette_name],
                self.palette_name in ("Protanopia", "Deuteranopia", "Tritanopia"), dyslexia, self.line_style_name,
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
