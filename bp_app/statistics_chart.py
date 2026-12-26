"""Patient snapshot chart using general adult reference thresholds."""

import tkinter as tk

from .chart_data import value_axis_ticks


ZONE_COLORS = {
    "Reference": "#8fd2a1",
    "Low": "#c2acf0",
    "Above ref.": "#f6e783",
    "High": "#ef9da8",
}


def chart_position(systolic, diastolic):
    if systolic >= 140 or diastolic >= 90:
        return "High"
    if systolic >= 120 or diastolic >= 80:
        return "Above ref."
    if systolic < 90 and diastolic < 60:
        return "Low"
    return "Reference"


def range_position(systolic, diastolic):
    low = systolic < 90 or diastolic < 60
    raised = systolic >= 120 or diastolic >= 80
    if low and raised:
        return "Mixed"
    if low:
        return "Low"
    if systolic >= 135 or diastolic >= 85:
        return "Home high"
    if raised:
        return "Above ref."
    return "Reference"


def reading_position(systolic, diastolic):
    if systolic <= 0 or diastolic <= 0 or systolic <= diastolic:
        return "Check"
    position = range_position(systolic, diastolic)
    if position == "Mixed":
        return "Low+high" if systolic >= 135 or diastolic >= 85 else "Low+raised"
    return position


class StatisticsChartRenderer:
    def redraw(self, _event=None):
        self.delete("all")
        self.axes = self.plot_bounds = None
        width, height = self.winfo_width(), self.winfo_height()
        if width < 150 or height < 120:
            return
        diastolics = [reading[2] for reading in self.readings]
        systolics = [reading[1] for reading in self.readings]
        x_ticks = (value_axis_ticks([40, 100, *diastolics], 5)
                   if any(value < 40 or value > 100 for value in diastolics) else tuple(range(40, 101, 10)))
        y_ticks = (value_axis_ticks([70, 190, *systolics], 5)
                   if any(value < 70 or value > 190 for value in systolics) else tuple(range(70, 191, 10)))
        xmin, xmax = x_ticks[0], x_ticks[-1]
        ymin, ymax = y_ticks[0], y_ticks[-1]
        tick_width = max(int(self.tk.call("font", "measure", "TkDefaultFont", str(value))) for value in y_ticks)
        left, top, right, bottom = 36 + tick_width, 12, width - 18, height - 46
        if right - left < 80 or bottom - top < 60:
            return
        plot_width = min(right - left, (bottom - top) * 0.86)
        plot_height = plot_width / 0.86
        left += (right - left - plot_width) / 2
        right = left + plot_width
        top += (bottom - top - plot_height) / 2
        bottom = top + plot_height
        self.axes = (xmin, xmax, ymin, ymax)
        self.plot_bounds = (left, top, right, bottom)

        def x_pos(value):
            return left + (value - xmin) * (right - left) / (xmax - xmin)

        def y_pos(value):
            return bottom - (value - ymin) * (bottom - top) / (ymax - ymin)

        xs = (xmin, 60, 80, 90, xmax)
        ys = (ymin, 90, 120, 140, ymax)
        for x0, x1 in zip(xs, xs[1:]):
            for y0, y1 in zip(ys, ys[1:]):
                x0, x1 = max(xmin, x0), min(xmax, x1)
                y0, y1 = max(ymin, y0), min(ymax, y1)
                if x0 >= x1 or y0 >= y1:
                    continue
                zone = chart_position((y0 + y1) / 2, (x0 + x1) / 2)
                self.create_rectangle(x_pos(x0), y_pos(y1), x_pos(x1), y_pos(y0),
                                      fill=ZONE_COLORS[zone], outline="", tags=("zone", zone))
        for value in x_ticks:
            x = x_pos(value)
            self.create_line(x, top, x, bottom, fill="#ffffff", tags="grid")
            self.create_text(x, bottom + 7, text=str(value), anchor="n", fill="#203550", tags="x-tick")
        for value in y_ticks:
            y = y_pos(value)
            self.create_line(left, y, right, y, fill="#ffffff", tags="grid")
            self.create_text(left - 6, y, text=str(value), anchor="e", fill="#203550", tags="y-tick")
        positions = [(x_pos(reading[2]), y_pos(reading[1])) for reading in self.readings]
        for label, x0, x1, y0, y1 in (
            ("Low", xmin, 60, ymin, 90),
            ("Reference", 60, 80, 90, 120),
            ("Above ref.", xmin, 90, 120, 140),
            ("High", xmin, xmax, 140, ymax),
        ):
            x0, x1 = max(xmin, x0), min(xmax, x1)
            y0, y1 = max(ymin, y0), min(ymax, y1)
            if x0 >= x1 or y0 >= y1:
                continue
            item = self.create_text(x_pos((x0 + x1) / 2), y_pos((y0 + y1) / 2),
                                    text=label, fill="#000000", font=("TkDefaultFont", 9, "bold"),
                                    tags=("zone-label",))
            label_left, label_top, label_right, label_bottom = self.bbox(item)
            if (label_left < x_pos(x0) + 2 or label_right > x_pos(x1) - 2
                    or label_top < y_pos(y1) + 2 or label_bottom > y_pos(y0) - 2
                    or any(label_left - 10 <= x <= label_right + 10
                           and label_top - 10 <= y <= label_bottom + 10 for x, y in positions)):
                self.delete(item)
        self.create_rectangle(left, top, right, bottom, outline="#60748b", tags="axis")
        self.create_text((left + right) / 2, bottom + 38, text="Diastolic (bottom number) mmHg",
                         fill="#203550", tags="axis-title")
        self.create_text(left - tick_width - 26, (top + bottom) / 2,
                         text="Systolic (top number) mmHg", angle=90,
                         fill="#203550", tags="axis-title")

        for first, second in zip(positions, positions[1:]):
            if first != second:
                self.create_line(*first, *second, fill="#174c84", width=2, dash=(5, 3), arrow=tk.LAST,
                                 arrowshape=(8, 10, 4), tags="progression")
        for index, (x, y) in enumerate(positions, start=1):
            latest = index == len(positions)
            self.create_oval(x - 9, y - 9, x + 9, y + 9, fill="#ffffff",
                             outline="#174c84", width=3 if latest else 1,
                             tags=("point", f"point-{index}", "latest" if latest else "previous"))
            self.create_text(x, y, text=str(index), fill="#17365b", font=("TkDefaultFont", 8, "bold"),
                             tags=("point-number", f"point-number-{index}"))
        if not positions:
            self.create_text((left + right) / 2, (top + bottom) / 2, text="No readings in the selected period",
                             fill="#203550", width=max(1, right - left - 12), tags="empty")


class StatisticsChart(tk.Canvas, StatisticsChartRenderer):
    def __init__(self, parent):
        super().__init__(parent, background="white", highlightthickness=0, width=1, height=1)
        self._preserve_appearance = True
        self.readings = ()
        self.axes = None
        self.plot_bounds = None
        self.bind("<Configure>", self.redraw)

    def set_data(self, readings):
        self.readings = tuple(readings)
        self.redraw()
