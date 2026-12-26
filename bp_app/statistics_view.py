"""Read-only statistics for the selected measurement date range."""

import math
import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from .dashboard import WrappingFrame, round_chart_value


class MeasurementStatistics(ttk.Frame):
    def __init__(self, parent, load_measurements, brand_image=None):
        super().__init__(parent, padding=8, style="Dashboard.TFrame")
        self.load_measurements = load_measurements
        self.period_text = tk.StringVar(master=self, value="Selected period: unavailable")
        self.count_text = tk.StringVar(master=self, value="Measurements included: unavailable")
        self.values = {}

        summary = ttk.Frame(self, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        summary.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        summary_row = WrappingFrame(summary, style="DashboardCard.TFrame", gap=8)
        summary_row.pack(fill="x")
        summary_row.add(ttk.Label(summary_row, text="MEASUREMENT STATISTICS", style="DashboardMuted.TLabel"))
        summary_row.add(ttk.Label(summary_row, textvariable=self.period_text, style="DashboardCard.TLabel"))
        summary_row.add(ttk.Label(summary_row, textvariable=self.count_text, style="DashboardCard.TLabel"))
        summary_row.add(ttk.Label(
            summary_row, text="Read-only statistics. Values use the Measurement History date filter.",
            style="DashboardMuted.TLabel",
        ))
        for variable in (self.period_text, self.count_text):
            variable.trace_add("write", lambda *_args: summary_row.schedule_layout())
        self.columnconfigure(0, weight=1)
        for row, group in enumerate(("Averages", "Minimums", "Maximums"), start=1):
            frame = ttk.Frame(self, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
            frame.grid(row=row, column=0, sticky="nsew", pady=(0, 6) if row < 3 else 0)
            self.rowconfigure(row, weight=1, uniform="statistics")
            ttk.Label(frame, text=group.upper(), style="DashboardMuted.TLabel").grid(
                row=0, column=0, columnspan=3, sticky="w", pady=(0, 5),
            )
            self.values[group] = []
            for column, (label, unit) in enumerate((
                ("Systolic", "mmHg"), ("Diastolic", "mmHg"), ("Pulse", "bpm"),
            )):
                frame.columnconfigure(column, weight=1, uniform="statistics")
                ttk.Label(frame, text=label, style="DashboardMuted.TLabel").grid(row=1, column=column, sticky="w")
                value = tk.StringVar(master=self, value="-")
                self.values[group].append((value, unit))
                ttk.Label(frame, textvariable=value, style="DashboardCard.TLabel",
                          font=("TkDefaultFont", 14, "bold")).grid(
                    row=2, column=column, sticky="w", pady=(3, 0),
                )
            frame.rowconfigure(2, weight=1)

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
