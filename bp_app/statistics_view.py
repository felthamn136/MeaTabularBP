"""Read-only statistics for the selected measurement date range."""

import math
import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from .branding import create_brand_label
from .dashboard import round_chart_value


class MeasurementStatistics(ttk.Frame):
    def __init__(self, parent, load_measurements, brand_image=None):
        super().__init__(parent, padding=8)
        self.load_measurements = load_measurements
        self.period_text = tk.StringVar(master=self, value="Selected period: unavailable")
        self.count_text = tk.StringVar(master=self, value="Measurements included: unavailable")
        self.values = {}

        header = ttk.Frame(self)
        header.pack(fill="x")
        self.brand_label = create_brand_label(header, brand_image)
        if self.brand_label is not None:
            self.brand_label.pack(side="right", anchor="ne", padx=(8, 0))
        labels = ttk.Frame(header)
        labels.pack(side="left", fill="x", expand=True)
        ttk.Label(labels, text="Measurement Statistics", font=("TkDefaultFont", 11, "bold")).pack(
            anchor="w", pady=(0, 8)
        )
        ttk.Label(labels, textvariable=self.period_text).pack(anchor="w")
        ttk.Label(labels, textvariable=self.count_text).pack(anchor="w", pady=(0, 6))
        for group in ("Averages", "Minimums", "Maximums"):
            frame = ttk.LabelFrame(self, text=group, padding=8)
            frame.pack(fill="x", pady=(0, 10))
            self.values[group] = []
            for column, (label, unit) in enumerate((
                ("Systolic", "mmHg"), ("Diastolic", "mmHg"), ("Pulse", "bpm"),
            )):
                frame.columnconfigure(column, weight=1, uniform="statistics")
                ttk.Label(frame, text=label).grid(row=0, column=column, sticky="w")
                value = tk.StringVar(master=self, value="-")
                self.values[group].append((value, unit))
                ttk.Label(frame, textvariable=value, font=("TkDefaultFont", 10, "bold")).grid(
                    row=1, column=column, sticky="w", pady=(3, 0)
                )
        ttk.Label(
            self,
            text="Read-only statistics. Values use the Measurement History date filter.",
        ).pack(anchor="w", pady=(4, 0))

    def refresh(self):
        try:
            rows, period = self.load_measurements()
            measurements = [tuple(float(value) for value in row[1:4]) for row in rows]
            if any(len(values) != 3 or not all(math.isfinite(value) for value in values) for values in measurements):
                raise ValueError("A reading contains an invalid statistics value.")
            if measurements:
                columns = tuple(zip(*measurements))
                results = (
                    tuple(round_chart_value(math.fsum(column) / len(column)) for column in columns),
                    tuple(round_chart_value(min(column)) for column in columns),
                    tuple(round_chart_value(max(column)) for column in columns),
                )
            else:
                results = (("-",) * 3,) * 3
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError) as exc:
            self.period_text.set("Selected period: unavailable")
            self.count_text.set("Measurements included: unavailable")
            for values in self.values.values():
                for value, _ in values:
                    value.set("-")
            messagebox.showerror("Could not load measurement statistics", str(exc), parent=self.winfo_toplevel())
            return False
        self.period_text.set(f"Selected period: {period}")
        self.count_text.set(f"Measurements included: {len(measurements)}")
        for group, result in zip(self.values.values(), results):
            for (value, unit), number in zip(group, result):
                value.set("-" if number == "-" else f"{number} {unit}")
        return True
