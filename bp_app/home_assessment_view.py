"""Review a temporary home-monitoring assessment without changing readings."""

import sqlite3
import tkinter as tk
from datetime import date, timedelta
from tkinter import messagebox, ttk

from .date_picker import DatePicker, format_custom_date
from .home_assessment import (
    assessment_session_label, assessment_warnings, build_assessment, load_assessment_readings,
)
from .report_data import earliest_report_date


class HomeAssessmentDialog(tk.Toplevel):
    def __init__(self, parent, database, parse_date, center_window, calendar_icons, open_report):
        super().__init__(parent)
        self.withdraw()
        self.transient(parent)
        self.title("Home Monitoring Assessment")
        self.database = database
        self.parse_date = parse_date
        self.open_report = open_report
        self.candidates = ()
        self.loaded_period = None
        self.selected = set()
        self.assessment = None
        self.start = tk.StringVar(master=self, value=format_custom_date(date.today() - timedelta(days=6)))
        self.end = tk.StringVar(master=self, value=format_custom_date(date.today()))
        self.status = tk.StringVar(master=self, value="Choose the monitoring period and load readings.")

        content = ttk.Frame(self, padding=12)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Home Monitoring Assessment", font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        ttk.Label(
            content,
            text="Patient-selected assessment for review by a clinician; not a diagnosis. "
                 "Readings and session assignments are not changed.",
            wraplength=950, justify="left",
        ).pack(anchor="w", pady=(5, 8))
        dates = ttk.Frame(content)
        dates.pack(fill="x")
        for label, variable in (("Monitoring start (day 1)", self.start), ("Monitoring end", self.end)):
            part = ttk.Frame(dates)
            part.pack(side="left", padx=(0, 16))
            ttk.Label(part, text=f"{label} DD/MM/YYYY").pack(anchor="w")
            row = ttk.Frame(part)
            row.pack()
            ttk.Entry(row, textvariable=variable, width=12).pack(side="left")
            button = ttk.Button(
                row, text=f"Choose {label} date", image=(calendar_icons[0], "disabled", calendar_icons[1]),
                compound="image", width=3,
            )
            button.configure(command=lambda v=variable, anchor=button: self.open_calendar(v, anchor))
            button.pack(side="left", padx=(5, 0))
        ttk.Button(dates, text="Load readings", command=self.load_period).pack(side="left", anchor="s")
        ttk.Label(
            content,
            text="Select readings below, then choose Confirm selected. Automatic sessions use tracking days; "
                 "other readings use calendar dates. Confirm day 1 too; it will be excluded "
                 "from the average. Unassigned readings are not automatically classified. "
                 "The assessment report lists all shown readings, including those not selected.",
            wraplength=950, justify="left",
        ).pack(anchor="w", pady=(10, 4))

        table_frame = ttk.Frame(content)
        table_frame.pack(fill="both", expand=True)
        self.readings_table = ttk.Treeview(
            table_frame, columns=("datetime", "pressure", "session", "assessment"), show="headings",
            selectmode="extended", height=7,
        )
        for key, title, width in (
            ("datetime", "Measurement date and time", 180), ("pressure", "Blood pressure (mmHg)", 160),
            ("session", "Assigned session", 240), ("assessment", "Assessment", 170),
        ):
            self.readings_table.heading(key, text=title)
            self.readings_table.column(key, width=width, minwidth=100, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.readings_table.yview)
        self.readings_table.configure(yscrollcommand=scrollbar.set)
        self.readings_table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        selection_actions = ttk.Frame(content)
        selection_actions.pack(fill="x", pady=(5, 8))
        ttk.Button(selection_actions, text="Confirm selected", command=lambda: self.change_selection(True)).pack(
            side="left", padx=(0, 8),
        )
        ttk.Button(selection_actions, text="Remove selected", command=lambda: self.change_selection(False)).pack(
            side="left", padx=(0, 8),
        )
        ttk.Button(selection_actions, text="Confirm all shown", command=self.confirm_all).pack(side="left")
        ttk.Button(selection_actions, text="Calculate assessment", command=self.calculate).pack(side="right")

        result_frame = ttk.LabelFrame(content, text="Assessment and review notes", padding=5)
        result_frame.pack(fill="both", expand=True)
        self.result = tk.Text(result_frame, height=7, wrap="word", state="disabled")
        result_scroll = ttk.Scrollbar(result_frame, orient="vertical", command=self.result.yview)
        self.result.configure(yscrollcommand=result_scroll.set)
        self.result.pack(side="left", fill="both", expand=True)
        result_scroll.pack(side="right", fill="y")
        ttk.Label(content, textvariable=self.status, wraplength=950).pack(anchor="w", pady=(6, 4))
        actions = ttk.Frame(content)
        actions.pack(fill="x")
        self.report_button = ttk.Button(
            actions, text="Open GP report with this assessment", command=self.report, state="disabled",
        )
        self.report_button.pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Close", command=self.close).pack(side="left")
        self.start.trace_add("write", self.period_changed)
        self.end.trace_add("write", self.period_changed)
        self.protocol("WM_DELETE_WINDOW", self.close)
        center_window(self, parent)
        self.grab_set()

    def set_result(self, value):
        self.result.configure(state="normal")
        self.result.delete("1.0", "end")
        self.result.insert("1.0", value)
        self.result.configure(state="disabled")

    def invalidate_assessment(self):
        self.assessment = None
        self.report_button.configure(state="disabled")
        self.set_result("")

    def period_changed(self, *_args):
        self.loaded_period = None
        self.candidates = ()
        self.selected.clear()
        self.readings_table.delete(*self.readings_table.get_children())
        self.invalidate_assessment()
        self.status.set("The period changed. Load readings and review the selection again.")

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

    def load_period(self):
        self.period_changed()
        try:
            start, end = self.parse_date(self.start.get()), self.parse_date(self.end.get())
            if start > end:
                raise ValueError("The start date must be on or before the end date.")
            if start < earliest_report_date(end):
                raise ValueError("The assessment period cannot exceed one year.")
            readings = load_assessment_readings(self.database, start, end)
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError) as exc:
            self.status.set("Could not load assessment readings.")
            messagebox.showerror("Could not load assessment", str(exc), parent=self)
            return
        self.loaded_period = (start, end)
        self.candidates = readings
        self.refresh_rows()
        self.status.set(f"Loaded {len(readings)} readings. Confirm the readings that belong to this assessment.")

    def refresh_rows(self):
        selected_rows = set(self.readings_table.selection())
        self.readings_table.delete(*self.readings_table.get_children())
        for index, reading in enumerate(self.candidates):
            if reading.timestamp not in self.selected:
                disposition = "Not selected"
            elif reading.timestamp.date() == self.loaded_period[0]:
                disposition = "Excluded: day 1"
            else:
                disposition = "Included"
            self.readings_table.insert("", "end", iid=str(index), values=(
                reading.timestamp.strftime("%d/%m/%Y %H:%M:%S"),
                f"{reading.systolic}/{reading.diastolic}", assessment_session_label(reading), disposition,
            ))
        self.readings_table.selection_set([item for item in selected_rows if self.readings_table.exists(item)])

    def change_selection(self, include):
        items = self.readings_table.selection()
        if not items:
            messagebox.showerror("Select readings", "Select one or more readings in the table first.", parent=self)
            return
        timestamps = {self.candidates[int(item)].timestamp for item in items}
        if include:
            self.selected.update(timestamps)
        else:
            self.selected.difference_update(timestamps)
        self.invalidate_assessment()
        self.refresh_rows()
        self.status.set(f"{len(self.selected)} readings confirmed. Calculate and review the assessment.")

    def confirm_all(self):
        if not self.candidates:
            messagebox.showerror("No readings", "Load a period with readings first.", parent=self)
            return
        if not messagebox.askyesno(
            "Confirm all readings",
            "Confirm every reading shown belongs to this monitoring period? "
            "Readings from day 1 will be excluded from the assessment average.",
            parent=self,
        ):
            return
        self.selected = {reading.timestamp for reading in self.candidates}
        self.invalidate_assessment()
        self.refresh_rows()
        self.status.set(f"{len(self.selected)} readings confirmed. Calculate and review the assessment.")

    def calculate(self):
        self.invalidate_assessment()
        try:
            if self.loaded_period is None:
                raise ValueError("Load a monitoring period first.")
            current = load_assessment_readings(self.database, *self.loaded_period)
            if current != self.candidates:
                self.period_changed()
                raise ValueError("Readings or sessions changed. Load the period and review the selection again.")
            assessment = build_assessment(*self.loaded_period, self.candidates, self.selected)
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError) as exc:
            self.status.set("No assessment is ready to review.")
            messagebox.showerror("Could not calculate assessment", str(exc), parent=self)
            return
        self.assessment = assessment
        average = assessment.average
        summary = (
            f"Blood pressure average: {average[0]}/{average[1]} mmHg "
            f"from {len(assessment.included)} included readings."
            if average is not None else "No average: no confirmed readings remain after excluding day 1."
        )
        self.set_result(
            summary + "\nDay 1 is excluded from this assessment only. Not a diagnosis.\n\n"
            + "\n".join(f"- {warning}" for warning in assessment_warnings(assessment))
        )
        self.report_button.configure(state="normal")
        self.status.set("Review the average, reading selection and all notes before opening a GP report.")

    def report(self):
        if self.assessment is None:
            messagebox.showerror("Assessment required", "Calculate and review the assessment first.", parent=self)
            return
        self.open_report(self.assessment, self)

    def close(self):
        self.grab_release()
        self.destroy()
