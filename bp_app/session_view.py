"""In-tab management of explicitly selected measurement sessions."""

import sqlite3
import tkinter as tk
from datetime import date, datetime
from tkinter import messagebox, ttk

from .dashboard import WrappingFrame, round_chart_value
from .date_picker import format_custom_date
from .sessions import (
    SessionConflictError, change_session_status, create_session, delete_session,
    load_session_workspace, update_session_assignments,
)


def format_session_time(value):
    if value is None:
        return ""
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().strftime("%d/%m/%Y %H:%M:%S")


def format_assigned_session(reading):
    if reading.session_id is None:
        return "Unclassified"
    if reading.session_date is None or reading.session_period is None:
        raise ValueError("Assigned session is missing its date or type.")
    session_date = format_custom_date(date.fromisoformat(reading.session_date))
    return f"#{reading.session_id} - {session_date} {reading.session_period.title()}"


def session_result(session):
    if not session.reading_count:
        return "No measurements"
    values = tuple(round_chart_value(total / session.reading_count) for total in (
        session.systolic_sum, session.diastolic_sum, session.bpm_sum
    ))
    prefix = "Single reading" if session.reading_count == 1 else f"Average of {session.reading_count}"
    return f"{prefix}: {values[0]}/{values[1]} mmHg, pulse {values[2]} bpm"


class MeasurementSessions(ttk.Frame):
    def __init__(self, parent, database, open_calendar, parse_date, calendar_icons, brand_image=None):
        super().__init__(parent, padding=8, style="Dashboard.TFrame")
        self.database = database
        self.parse_date = parse_date
        self.sessions = {}
        self.readings = {}
        self.loaded = False
        self.session_date = tk.StringVar(master=self, value=format_custom_date(date.today()))
        self.period = tk.StringVar(master=self, value="Morning")
        self.selection_text = tk.StringVar(master=self, value="No session selected.")
        self.status = tk.StringVar(master=self, value="Open Measurement Sessions to load sessions.")

        options = ttk.Frame(self, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        options.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        guidance = ttk.Label(
            options, text="Patient-selected sessions: review automatic assignments or manually assign readings. "
                          "Timing guidance is not medical advice.",
            style="DashboardCard.TLabel", justify="left",
        )
        guidance.pack(fill="x", pady=(1, 4))
        options.bind("<Configure>", lambda event: guidance.configure(wraplength=max(1, event.width - 18)))
        controls = WrappingFrame(options, style="DashboardCard.TFrame", gap=8)
        controls.pack(fill="x")
        period_group = ttk.Frame(controls, style="DashboardCard.TFrame")
        ttk.Label(period_group, text="Session", style="DashboardMuted.TLabel").pack(side="left")
        self.period_dropdown = ttk.Combobox(
            period_group, textvariable=self.period, values=("Morning", "Evening"), state="readonly", width=10
        )
        self.period_dropdown.pack(side="left", padx=(5, 0))
        controls.add(period_group)
        date_group = ttk.Frame(controls, style="DashboardCard.TFrame")
        ttk.Label(date_group, text="Date (DD/MM/YYYY):", style="DashboardMuted.TLabel").pack(side="left")
        self.date_entry = ttk.Entry(date_group, textvariable=self.session_date, width=12)
        self.date_entry.pack(side="left", padx=(5, 8))
        self.calendar_button = ttk.Button(
            date_group, text="Choose session date", image=(calendar_icons[0], "disabled", calendar_icons[1]),
            compound="image", width=3, command=lambda: open_calendar(self.session_date, self.calendar_button),
        )
        self.calendar_button.pack(side="left")
        controls.add(date_group)
        self.start_button = ttk.Button(
            controls, text="Start Session", command=self.start_session, style="DashboardPrimary.TButton",
        )
        controls.add(self.start_button)

        session_frame = ttk.Frame(self, padding=(8, 5), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        session_frame.grid(row=1, column=0, sticky="nsew")
        session_frame.rowconfigure(1, weight=1)
        session_frame.columnconfigure(0, weight=1)
        actions = WrappingFrame(session_frame, style="DashboardCard.TFrame", gap=8)
        actions.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        actions.add(ttk.Label(actions, text="SESSIONS", style="DashboardMuted.TLabel"))
        self.resume_button = ttk.Button(actions, text="Resume Selected", command=lambda: self.change_status("in_progress"),
                                        style="Dashboard.TButton")
        self.finish_button = ttk.Button(actions, text="Finish Selected", command=lambda: self.change_status("completed"),
                                        style="Dashboard.TButton")
        self.delete_button = ttk.Button(actions, text="Delete Selected", command=self.delete, style="Dashboard.TButton")
        for button in (self.resume_button, self.finish_button, self.delete_button,
                       ttk.Button(actions, text="Refresh Sessions", command=self.refresh, style="Dashboard.TButton")):
            actions.add(button)
        self.sessions_table = self.make_table(session_frame, (
            ("id", "ID", 55), ("date", "Date", 100), ("period", "Session", 90),
            ("status", "Status", 100), ("started", "Started", 155), ("finished", "Finished", 155),
        ), "browse")
        self.sessions_table.bind("<<TreeviewSelect>>", self.show_selection)
        selection = ttk.Label(session_frame, textvariable=self.selection_text, style="DashboardCard.TLabel", justify="left")
        selection.grid(row=2, column=0, sticky="ew", pady=(3, 0))
        session_frame.bind("<Configure>", lambda event: selection.configure(wraplength=max(1, event.width - 18)))

        assignment_frame = ttk.Frame(self, padding=(8, 5), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        assignment_frame.grid(row=2, column=0, sticky="nsew", pady=(6, 0))
        assignment_frame.rowconfigure(1, weight=1)
        assignment_frame.columnconfigure(0, weight=1)
        ttk.Label(assignment_frame, text="PATIENT-CONFIRMED MEASUREMENT ASSIGNMENT",
                  style="DashboardMuted.TLabel").grid(row=0, column=0, sticky="w")
        self.readings_table = self.make_table(assignment_frame, (
            ("id", "ID", 55), ("datetime", "Measurement date/time", 170),
            ("pressure", "Blood pressure", 140), ("pulse", "Pulse", 90),
            ("session", "Assigned session", 240),
        ), "extended")
        actions = WrappingFrame(assignment_frame, style="DashboardCard.TFrame", gap=8)
        actions.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        self.assign_button = ttk.Button(
            actions, text="Assign / Reassign Selected", command=self.assign, style="DashboardPrimary.TButton",
        )
        self.unassign_button = ttk.Button(actions, text="Unassign Selected", command=self.unassign,
                                          style="Dashboard.TButton")
        for button in (
            self.assign_button, self.unassign_button,
            ttk.Button(actions, text="Select Unassigned", command=self.select_unassigned, style="Dashboard.TButton"),
            ttk.Button(actions, text="Refresh Measurements", command=self.refresh, style="Dashboard.TButton"),
        ):
            actions.add(button)

        summary_frame = ttk.Frame(self, padding=(8, 5), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        summary_frame.grid(row=3, column=0, sticky="nsew", pady=(6, 0))
        summary_frame.rowconfigure(1, weight=1)
        summary_frame.columnconfigure(0, weight=1)
        summary_header = WrappingFrame(summary_frame, style="DashboardCard.TFrame", gap=8)
        summary_header.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        summary_header.add(ttk.Label(summary_header, text="SESSION SUMMARIES (DESCRIPTIVE ONLY)",
                                     style="DashboardMuted.TLabel"))
        summary_header.add(ttk.Button(summary_header, text="Refresh Summaries", command=self.refresh,
                                      style="Dashboard.TButton"))
        self.summary_table = self.make_table(summary_frame, (
            ("id", "ID", 55), ("date", "Date", 100), ("period", "Type", 80),
            ("status", "Status", 100), ("count", "Readings", 75), ("result", "Result", 300),
        ), "browse")
        status = ttk.Label(self, textvariable=self.status, style="DashboardBrand.TLabel", font="TkDefaultFont",
                           justify="left")
        status.grid(row=4, column=0, sticky="ew", pady=(4, 0))
        self.bind("<Configure>", lambda event: status.configure(wraplength=max(1, event.width - 18)), add="+")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1, minsize=95)
        self.rowconfigure(2, weight=1, minsize=95)
        self.rowconfigure(3, weight=1, minsize=95)

    @staticmethod
    def make_table(parent, columns, selectmode):
        container = ttk.Frame(parent, style="DashboardCard.TFrame")
        container.grid(row=1, column=0, sticky="nsew")
        container.rowconfigure(0, weight=1)
        container.columnconfigure(0, weight=1)
        table = ttk.Treeview(
            container, columns=[column[0] for column in columns], show="headings", selectmode=selectmode, height=3,
            style="History.Treeview",
        )
        for key, heading, width in columns:
            table.heading(key, text=heading)
            table.column(key, width=width, minwidth=width, anchor="center")
        vertical = ttk.Scrollbar(container, orient="vertical", command=table.yview)
        horizontal = ttk.Scrollbar(container, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        return table

    def refresh(self):
        try:
            sessions, readings = load_session_workspace(self.database)
            session_rows = [
                (session, (
                    session.session_id, format_custom_date(date.fromisoformat(session.session_date)),
                    session.period.title(), "In progress" if session.status == "in_progress" else "Completed",
                    format_session_time(session.created_utc), format_session_time(session.finished_utc),
                )) for session in sessions
            ]
            reading_rows = [
                (reading, (
                    reading.reading_id, datetime.fromisoformat(reading.timestamp).strftime("%d/%m/%Y %H:%M:%S"),
                    f"{reading.systolic}/{reading.diastolic} mmHg", f"{reading.bpm} bpm",
                    format_assigned_session(reading),
                )) for reading in readings
            ]
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.loaded = False
            self.status.set("Could not refresh sessions. Retry before making changes.")
            messagebox.showerror("Could not load sessions", str(exc), parent=self.winfo_toplevel())
            return False
        selected_sessions = set(self.sessions_table.selection())
        selected_readings = set(self.readings_table.selection())
        for table in (self.sessions_table, self.readings_table, self.summary_table):
            table.delete(*table.get_children())
        self.sessions = {session.session_id: session for session in sessions}
        self.readings = {reading.reading_id: reading for reading in readings}
        for session, values in session_rows:
            self.sessions_table.insert("", "end", iid=str(session.session_id), values=values)
            self.summary_table.insert("", "end", iid=str(session.session_id), values=(
                *values[:4], session.reading_count, session_result(session)
            ))
        for reading, values in reading_rows:
            self.readings_table.insert("", "end", iid=str(reading.reading_id), values=values)
        self.sessions_table.selection_set([item for item in selected_sessions if self.sessions_table.exists(item)])
        self.readings_table.selection_set([item for item in selected_readings if self.readings_table.exists(item)])
        self.loaded = True
        self.show_selection()
        self.status.set(f"Loaded {len(sessions)} sessions and {len(readings)} measurements.")
        return True

    def show_selection(self, _event=None):
        selected = self.sessions_table.selection()
        session = self.sessions.get(int(selected[0])) if selected else None
        self.selection_text.set(
            f"Selected: #{session.session_id} - {session.session_date} {session.period.title()} "
            f"({'In progress' if session.status == 'in_progress' else 'Completed'})"
            + (f" | {session.timing}" if session.timing else "")
            if session else "No session selected."
        )

    def select_unassigned(self):
        if not self.loaded:
            self.status.set("Refresh sessions before selecting measurements.")
            return
        items = [str(reading.reading_id) for reading in self.readings.values() if reading.session_id is None]
        self.readings_table.selection_set(items)
        self.status.set(f"Selected {len(items)} unassigned measurements for review.")

    def require_selection(self, table, items, label):
        if not self.loaded:
            raise ValueError("Refresh sessions before making changes.")
        selected = table.selection()
        if not selected:
            raise ValueError(f"Select {label} first.")
        return [items[int(item)] for item in selected]

    def start_session(self):
        try:
            if not self.loaded:
                raise ValueError("Refresh sessions before making changes.")
            session_date = self.parse_date(self.session_date.get())
            session_id = create_session(self.database, session_date.isoformat(), self.period.get().lower())
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("Could not start session", str(exc), parent=self.winfo_toplevel())
            return
        if self.refresh():
            self.sessions_table.selection_set(str(session_id))
            self.sessions_table.see(str(session_id))
            self.show_selection()
            self.status.set("Session started.")
        else:
            self.status.set("Session started, but refresh failed. Retry refresh before making changes.")

    def change_status(self, status):
        try:
            session = self.require_selection(self.sessions_table, self.sessions, "a session")[0]
            change_session_status(self.database, session, status)
        except (OSError, sqlite3.Error, ValueError, SessionConflictError) as exc:
            messagebox.showerror("Could not change session", str(exc), parent=self.winfo_toplevel())
            return
        if self.refresh():
            self.status.set("Session finished." if status == "completed" else "Session resumed.")
        else:
            self.status.set("Session updated, but refresh failed. Retry refresh before making changes.")

    def delete(self):
        try:
            session = self.require_selection(self.sessions_table, self.sessions, "a session")[0]
            if not messagebox.askyesno(
                "Delete session",
                f"Delete session #{session.session_id} ({session.session_date} {session.period.title()})?\n\n"
                f"Its {session.reading_count} assigned measurement(s) will become unclassified. "
                "The original measurements will not be deleted. Deleting the session cannot be undone.",
                parent=self.winfo_toplevel(),
            ):
                return
            delete_session(self.database, session)
        except (OSError, sqlite3.Error, ValueError, SessionConflictError) as exc:
            messagebox.showerror("Could not delete session", str(exc), parent=self.winfo_toplevel())
            return
        if self.refresh():
            self.status.set("Session deleted; its measurements are unclassified.")
        else:
            self.status.set("Session deleted, but refresh failed. Retry refresh before making changes.")

    def assign(self):
        try:
            session = self.require_selection(self.sessions_table, self.sessions, "a session")[0]
            readings = self.require_selection(self.readings_table, self.readings, "measurements")
            reassigned = sum(reading.session_id is not None and reading.session_id != session.session_id for reading in readings)
            if reassigned and not messagebox.askyesno(
                "Confirm reassignment",
                f"Move {reassigned} selected measurement(s) from their current session to session #{session.session_id}?",
                parent=self.winfo_toplevel(),
            ):
                return
            changed = update_session_assignments(self.database, readings, session)
        except (OSError, sqlite3.Error, ValueError, SessionConflictError) as exc:
            messagebox.showerror("Could not assign measurements", str(exc), parent=self.winfo_toplevel())
            return
        if self.refresh():
            self.status.set(f"Assigned or reassigned {changed} measurement(s).")
        else:
            self.status.set("Assignments saved, but refresh failed. Retry refresh before making changes.")

    def unassign(self):
        try:
            readings = self.require_selection(self.readings_table, self.readings, "measurements")
            changed = update_session_assignments(self.database, readings, None)
        except (OSError, sqlite3.Error, ValueError, SessionConflictError) as exc:
            messagebox.showerror("Could not unassign measurements", str(exc), parent=self.winfo_toplevel())
            return
        if self.refresh():
            self.status.set(f"Unassigned {changed} measurement(s).")
        else:
            self.status.set("Measurements unassigned, but refresh failed. Retry refresh before making changes.")
