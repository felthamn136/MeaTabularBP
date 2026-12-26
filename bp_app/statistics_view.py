"""Read-only statistics for the selected measurement date range."""

import math
import sqlite3
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from .dashboard import WrappingFrame, round_chart_value
from .statistics_chart import StatisticsChart, ZONE_COLORS, reading_position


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
            summary_row, text="Uses the History date filter.",
            style="DashboardMuted.TLabel",
        ))
        for variable in (self.period_text, self.count_text):
            variable.trace_add("write", lambda *_args: summary_row.schedule_layout())
        self.columnconfigure(0, weight=1)
        summaries = ttk.Frame(self, style="Dashboard.TFrame")
        summaries.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        for column, group in enumerate(("Averages", "Minimums", "Maximums")):
            summaries.columnconfigure(column, weight=1, uniform="statistics")
            frame = ttk.Frame(summaries, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
            frame.grid(row=0, column=column, sticky="nsew", padx=(0, 6) if column < 2 else 0)
            ttk.Label(frame, text=group.upper(), style="DashboardMuted.TLabel").grid(
                row=0, column=0, columnspan=3, sticky="w", pady=(0, 5),
            )
            self.values[group] = []
            for value_column, (label, unit) in enumerate((
                ("Systolic", "mmHg"), ("Diastolic", "mmHg"), ("Pulse", "bpm"),
            )):
                frame.columnconfigure(value_column, weight=1, uniform="statistics-values")
                ttk.Label(frame, text=label, style="DashboardMuted.TLabel").grid(
                    row=1, column=value_column, sticky="w")
                value = tk.StringVar(master=self, value="-")
                self.values[group].append((value, unit))
                ttk.Label(frame, textvariable=value, style="DashboardCard.TLabel",
                          font=("TkDefaultFont", 10, "bold")).grid(
                    row=2, column=value_column, sticky="w", pady=(3, 0),
                )

        body = ttk.Frame(self, style="Dashboard.TFrame")
        body.grid(row=2, column=0, sticky="nsew")
        self.rowconfigure(2, weight=1)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=3, uniform="snapshot")
        body.columnconfigure(1, weight=2, uniform="snapshot")
        chart_card = ttk.Frame(body, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        chart_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ttk.Label(chart_card, text="BLOOD PRESSURE SNAPSHOT", style="DashboardMuted.TLabel").pack(anchor="w")
        self.chart = StatisticsChart(chart_card)
        self.chart.pack(fill="both", expand=True)

        details = ttk.Frame(body, style="Dashboard.TFrame")
        details.grid(row=0, column=1, sticky="nsew")
        readings_card = ttk.Frame(details, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        readings_card.pack(fill="x", pady=(0, 6))
        self.snapshot_text = tk.StringVar(master=self, value="Latest readings in the selected period")
        ttk.Label(readings_card, textvariable=self.snapshot_text, style="DashboardMuted.TLabel").pack(anchor="w")
        self.readings_table = ttk.Treeview(
            readings_card, columns=("number", "date", "pressure", "range"), show="headings", height=4,
            style="History.Treeview", selectmode="none",
        )
        for column, heading, width, minimum in (
            ("number", "#", 22, 22), ("date", "Date / time", 88, 85),
            ("pressure", "mmHg", 58, 56), ("range", "Range", 76, 72),
        ):
            self.readings_table.heading(column, text=heading)
            self.readings_table.column(column, width=width, minwidth=minimum, stretch=column != "number")
        self.readings_table.tag_configure("latest", background="#dceffa", foreground="#17365b")
        self.readings_table.pack(fill="x", pady=(4, 0))

        key = ttk.Frame(details, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        key.pack(fill="x", pady=(0, 6))
        ttk.Label(key, text="KEY", style="DashboardMuted.TLabel").pack(anchor="w")
        ttk.Label(key, text="Numbers/arrows: oldest to latest; bold = latest",
                  style="DashboardCard.TLabel").pack(anchor="w")
        key_items = WrappingFrame(key, style="DashboardCard.TFrame", gap=6)
        key_items.pack(fill="x", pady=(3, 0))
        for name, label in (("Low", "Low"), ("Reference", "Reference"), ("Above ref.", "Above ref."),
                            ("High", "High (140/90)")):
            item = ttk.Frame(key_items, style="DashboardCard.TFrame")
            tk.Label(item, background=ZONE_COLORS[name], width=2, relief="solid", borderwidth=1).pack(
                side="left", padx=(0, 3))
            ttk.Label(item, text=label, style="DashboardCard.TLabel").pack(side="left")
            key_items.add(item)

        note = ttk.Frame(details, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        note.pack(fill="x")
        ttk.Label(note, text="NOTE", style="DashboardMuted.TLabel").pack(anchor="w")
        self.range_note = tk.StringVar(master=self)
        note_label = ttk.Label(note, textvariable=self.range_note, style="DashboardCard.TLabel",
                               justify="left", wraplength=300)
        note_label.pack(fill="x")
        note.bind("<Configure>", lambda event: note_label.configure(wraplength=max(1, event.width - 22)), add="+")
        self.set_snapshot(())

    def set_snapshot(self, readings):
        self.chart.set_data(readings)
        self.readings_table.delete(*self.readings_table.get_children())
        total = len(readings)
        for index, (timestamp, systolic, diastolic, _pulse) in enumerate(readings, start=1):
            self.readings_table.insert("", "end", values=(
                index, timestamp.strftime("%d/%m/%y %H:%M:%S"), f"{systolic} / {diastolic}",
                reading_position(systolic, diastolic),
            ), tags=("latest",) if index == total else ())
        self.range_note.set(
            "BP UK chart: low (<90 or <60) can be outside purple. Table: either number; "
            "home high >=135/85. Low+raised = mixed; check = invalid. "
            "Not a diagnosis; follow personal advice. NHS / BP UK."
        )

    def refresh(self):
        try:
            rows, period = self.load_measurements()
            measurements = [
                (datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S"),
                 *(value if isinstance(value, int) else float(value) for value in row[1:4]))
                for row in rows
            ]
            if any(len(values) != 4 or not all(math.isfinite(value) for value in values[1:])
                   for values in measurements):
                raise ValueError("A reading contains an invalid statistics value.")
            if measurements:
                columns = tuple(zip(*(reading[1:] for reading in measurements)))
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
            self.snapshot_text.set("Latest readings unavailable")
            self.set_snapshot(())
            self.range_note.set("Readings are unavailable. Reopen Statistics to retry.")
            for values in self.values.values():
                for value, _ in values:
                    value.set("-")
            messagebox.showerror("Could not load measurement statistics", str(exc), parent=self.winfo_toplevel())
            return False
        self.period_text.set(f"Selected period: {period}")
        self.count_text.set(f"Measurements included: {len(measurements)}")
        self.snapshot_text.set(f"LATEST READINGS (showing {min(4, len(measurements))} of {len(measurements)})")
        self.set_snapshot(tuple(sorted(measurements, key=lambda reading: reading[0])[-4:]))
        for group, result in zip(self.values.values(), results):
            for (value, unit), number in zip(group, result):
                value.set("-" if number == "-" else f"{number} {unit}")
        return True
