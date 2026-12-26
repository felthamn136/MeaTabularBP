"""Editable, multi-row manual measurement entry."""

import sqlite3
import tkinter as tk
from dataclasses import dataclass
from datetime import date, datetime
from tkinter import messagebox, ttk

from .date_picker import DatePicker, format_custom_date
from .manual_entry import parse_manual_measurement, save_manual_measurements
from .readings import measurement_warnings


@dataclass
class EntryRow:
    values: tuple
    initial: tuple
    widgets: list


class ManualEntryDialog(tk.Toplevel):
    def __init__(self, parent, database, parse_date, center_window, saved, calendar_icons):
        super().__init__(parent)
        self.withdraw()
        self.transient(parent)
        self.title("Manual entry")
        self.database = database
        self.parse_date = parse_date
        self.saved = saved
        self.calendar_icons = calendar_icons
        self.rows = []

        content = ttk.Frame(self, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Manual measurement entry", font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        ttk.Label(
            content,
            text="Enter each measurement on a separate row. Review or edit all rows before saving. "
                 "Movement and heartbeat indicators are not recorded for manual entries.",
            wraplength=760, justify="left",
        ).pack(anchor="w", pady=(8, 10))
        container = ttk.Frame(content)
        container.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(container, width=790, height=210, highlightthickness=0)
        vertical = ttk.Scrollbar(container, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vertical.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        vertical.pack(side="right", fill="y")
        self.entries = ttk.Frame(self.canvas)
        self.canvas.create_window(0, 0, window=self.entries, anchor="nw")
        self.entries.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        for column, label in enumerate((
            "Date (DD/MM/YYYY)", "", "Time (24-hour)", "Systolic\n(mmHg)",
            "Diastolic\n(mmHg)", "Pulse\n(bpm)", "",
        )):
            ttk.Label(self.entries, text=label, justify="left").grid(
                row=0, column=column, sticky="w", padx=(0, 8), pady=(0, 5),
            )

        actions = ttk.Frame(content)
        actions.pack(fill="x", pady=(12, 0))
        self.add_button = ttk.Button(actions, text="Add another entry", command=self.add_row)
        self.add_button.pack(side="left", padx=(0, 8))
        self.save_button = ttk.Button(actions, text="Save entries", command=self.save)
        self.save_button.pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Close", command=self.close).pack(side="left")
        ttk.Label(content, text="Times use HH:MM or HH:MM:SS. Each entry must have a unique date and time.").pack(
            anchor="w", pady=(8, 0)
        )
        self.add_row()
        self.protocol("WM_DELETE_WINDOW", self.close)
        center_window(self, parent)
        self.grab_set()

    def add_row(self):
        now = datetime.now().replace(microsecond=0)
        initial = (
            self.rows[-1].values[0].get().strip() if self.rows else format_custom_date(now.date()),
            "" if self.rows else now.strftime("%H:%M:%S"), "", "", "",
        )
        values = tuple(tk.StringVar(master=self, value=value) for value in initial)
        row = EntryRow(values, initial, [])
        row.widgets = [
            ttk.Entry(self.entries, textvariable=values[0], width=15),
            ttk.Button(
                self.entries, text="Choose measurement date",
                image=(self.calendar_icons[0], "disabled", self.calendar_icons[1]), compound="image", width=3,
            ),
            ttk.Entry(self.entries, textvariable=values[1], width=13),
            ttk.Entry(self.entries, textvariable=values[2], width=12),
            ttk.Entry(self.entries, textvariable=values[3], width=12),
            ttk.Entry(self.entries, textvariable=values[4], width=10),
            ttk.Button(self.entries, text="Remove", command=lambda: self.remove_row(row)),
        ]
        row.widgets[1].configure(command=lambda: self.open_calendar(values[0], row.widgets[1]))
        self.rows.append(row)
        self.layout_rows()
        self.entries.update_idletasks()
        self.canvas.yview_moveto(1)

    def layout_rows(self):
        for index, row in enumerate(self.rows, start=1):
            for column, widget in enumerate(row.widgets):
                widget.grid(row=index, column=column, sticky="w", padx=(0, 8), pady=3)

    def remove_row(self, row):
        values = tuple(variable.get() for variable in row.values)
        if values != row.initial and not messagebox.askyesno(
            "Remove entry", "Remove this unsaved entry?", parent=self,
        ):
            return
        self.rows.remove(row)
        for widget in row.widgets:
            widget.destroy()
        if not self.rows:
            self.add_row()
        else:
            self.layout_rows()

    def open_calendar(self, variable, anchor):
        try:
            initial = self.parse_date(variable.get()) if variable.get().strip() else date.today()
        except ValueError as exc:
            messagebox.showerror("Invalid date", str(exc), parent=self)
            return
        picker = DatePicker(self, initial, lambda selected: variable.set(format_custom_date(selected)), anchor)
        picker.window.bind(
            "<Destroy>",
            lambda event: self.grab_set() if event.widget is picker.window and self.winfo_exists() else None,
            add="+",
        )

    def save(self):
        measurements = []
        for index, row in enumerate(self.rows, start=1):
            try:
                measurements.append(parse_manual_measurement(tuple(value.get() for value in row.values), self.parse_date))
            except ValueError as exc:
                messagebox.showerror("Invalid measurement", f"Entry {index}: {exc}", parent=self)
                return
        flagged = [
            str(index) for index, item in enumerate(measurements, 1)
            if measurement_warnings(item.systolic, item.diastolic, item.pulse)
        ]
        if flagged and not messagebox.askyesno(
            "Check measurements",
            "Systolic is not greater than diastolic in entry " + ", ".join(flagged)
            + ". Check the original values. This is not a diagnosis.\n\nSave unchanged?",
            parent=self, default="no",
        ):
            return
        try:
            save_manual_measurements(self.database, measurements)
        except (OSError, sqlite3.Error, ValueError, OverflowError) as exc:
            messagebox.showerror("Could not save measurements", str(exc), parent=self)
            return
        count = len(measurements)
        messagebox.showinfo("Measurements saved", f"Saved {count} manual measurement(s).", parent=self)
        self.grab_release()
        self.destroy()
        self.saved(count)

    def close(self):
        dirty = len(self.rows) > 1 or any(
            tuple(variable.get() for variable in row.values) != row.initial for row in self.rows
        )
        if dirty and not messagebox.askyesno(
            "Discard manual entries", "Discard the unsaved manual entries?", parent=self,
        ):
            return False
        self.grab_release()
        self.destroy()
        return True
