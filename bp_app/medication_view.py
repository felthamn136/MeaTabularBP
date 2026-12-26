"""Medication register and patient-reported events."""

import sqlite3
import tkinter as tk
from datetime import date
from tkinter import messagebox, ttk

from .dashboard import WrappingFrame
from .date_picker import format_custom_date
from .medications import (
    EventInput, MedicationConflictError, MedicationInput, REPORTED_STATUSES,
    load_medication_workspace, save_medication, save_medication_event,
)


STATUS_LABELS = {value: label for label, value in REPORTED_STATUSES.items()}


def display_date(value):
    return format_custom_date(date.fromisoformat(value)) if value else ""


class MedicationDialog(tk.Toplevel):
    def __init__(self, owner, previous=None):
        super().__init__(owner.winfo_toplevel())
        self.withdraw()
        self.owner = owner
        self.previous = previous
        self.title("Edit medication" if previous else "Add medication")
        self.transient(owner.winfo_toplevel())
        self.resizable(False, False)
        values = (
            (previous.name, previous.strength, previous.schedule,
             display_date(previous.start_date), display_date(previous.end_date), previous.status.title())
            if previous else ("", "", "", "", "", "Active")
        )
        self.variables = tuple(tk.StringVar(master=self, value=value) for value in values)
        self.initial_values = values
        content = ttk.Frame(self, padding=12)
        content.pack(fill="both", expand=True)
        for index, (label, variable) in enumerate(zip((
            "Medication name *", "Strength", "Prescribed schedule",
            "Start date (DD/MM/YYYY)", "End date (DD/MM/YYYY)", "Status",
        ), self.variables)):
            ttk.Label(content, text=label).grid(row=index, column=0, sticky="w", padx=(0, 12), pady=4)
            if index == 5:
                field = ttk.Combobox(content, textvariable=variable, values=("Active", "Archived"), state="readonly")
            else:
                field = ttk.Entry(content, textvariable=variable, width=35)
            field.grid(row=index, column=1, sticky="ew", pady=4)
        ttk.Label(content, text="Record prescribed information only; no treatment or dosage advice is provided.").grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        actions = ttk.Frame(content)
        actions.grid(row=7, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.save_button = ttk.Button(actions, text="Save", command=self.save)
        self.save_button.pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Cancel", command=self.close).pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self.close)
        owner.center_window(self, owner.winfo_toplevel())
        self.grab_set()

    def save(self):
        values = [variable.get().strip() for variable in self.variables]
        try:
            start = self.owner.parse_date(values[3]).isoformat() if values[3] else ""
            end = self.owner.parse_date(values[4]).isoformat() if values[4] else ""
            data = MedicationInput(values[0], values[1], values[2], start, end, values[5].lower())
            if (
                self.previous is not None and data.name != self.previous.name
                and any(event.medication_id == self.previous.medication_id for event in self.owner.events.values())
                and not messagebox.askyesno(
                    "Change medication name",
                    "This also changes the medication name shown for existing events. "
                    "For a different medication, archive this record and add a new one instead.\n\nContinue?",
                    parent=self,
                )
            ):
                return
            record_id = save_medication(self.owner.database, data, self.previous)
        except (OSError, sqlite3.Error, ValueError, MedicationConflictError) as exc:
            messagebox.showerror("Could not save medication", str(exc), parent=self)
            return
        self.destroy()
        self.owner.after_save("Medication", self.owner.medication_table, record_id)

    def close(self):
        if tuple(variable.get() for variable in self.variables) != self.initial_values:
            if not messagebox.askyesno("Discard changes", "Discard unsaved medication changes?", parent=self):
                return
        self.destroy()


class EventDialog(tk.Toplevel):
    def __init__(self, owner, previous=None):
        super().__init__(owner.winfo_toplevel())
        self.withdraw()
        self.owner = owner
        self.previous = previous
        self.title("Edit medication event" if previous else "Record medication event")
        self.transient(owner.winfo_toplevel())
        self.resizable(False, False)
        self.medications = tuple(owner.medications.values())
        self.medication_labels = tuple(
            f"#{item.medication_id} - {item.name}"
            + (f" ({item.strength})" if item.strength else "")
            + (" [Archived]" if item.status == "archived" else "")
            for item in self.medications
        )
        self.event_date = tk.StringVar(master=self, value=display_date(previous.event_date) if previous else format_custom_date(date.today()))
        self.reported_status = tk.StringVar(master=self, value=STATUS_LABELS[previous.reported_status] if previous else "")
        self.actual_time = tk.StringVar(master=self, value=previous.actual_time if previous else "")
        content = ttk.Frame(self, padding=12)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Medication *").grid(row=0, column=0, sticky="w", padx=(0, 12), pady=4)
        self.medication_choice = ttk.Combobox(content, values=self.medication_labels, state="readonly", width=42)
        self.medication_choice.grid(row=0, column=1, sticky="ew", pady=4)
        selected_id = previous.medication_id if previous else owner.selected_medication_id()
        selected_index = next((index for index, item in enumerate(self.medications) if item.medication_id == selected_id), -1)
        if selected_index >= 0:
            self.medication_choice.current(selected_index)
        for row, (label, variable) in enumerate((
            ("Event date * (DD/MM/YYYY)", self.event_date), ("Reported status *", self.reported_status),
            ("Actual time (HH:MM, optional)", self.actual_time),
        ), start=1):
            ttk.Label(content, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=4)
            if row == 2:
                field = ttk.Combobox(content, textvariable=variable, values=tuple(REPORTED_STATUSES), state="readonly")
            else:
                field = ttk.Entry(content, textvariable=variable)
            field.grid(row=row, column=1, sticky="ew", pady=4)
        ttk.Label(content, text="Notes (optional)").grid(row=4, column=0, sticky="nw", padx=(0, 12), pady=4)
        self.notes = tk.Text(content, height=3, width=42)
        self.notes.grid(row=4, column=1, sticky="ew", pady=4)
        if previous:
            self.notes.insert("1.0", previous.notes)
        ttk.Label(
            content, text="Patient-reported only. No entry does not mean a missed dose.",
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
        actions = ttk.Frame(content)
        actions.grid(row=6, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.save_button = ttk.Button(actions, text="Save", command=self.save)
        self.save_button.pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Cancel", command=self.close).pack(side="left")
        self.initial_values = self.current_values()
        self.protocol("WM_DELETE_WINDOW", self.close)
        owner.center_window(self, owner.winfo_toplevel())
        self.grab_set()

    def current_values(self):
        return (
            self.medication_choice.current(), self.event_date.get(), self.reported_status.get(),
            self.actual_time.get(), self.notes.get("1.0", "end-1c"),
        )

    def save(self):
        selected, day, status, actual_time, notes = self.current_values()
        try:
            if selected < 0:
                raise ValueError("Select a medication.")
            if status not in REPORTED_STATUSES:
                raise ValueError("Choose the patient-reported status.")
            data = EventInput(
                self.owner.parse_date(day).isoformat(), REPORTED_STATUSES[status], actual_time.strip(), notes.strip()
            )
            record_id = save_medication_event(
                self.owner.database, self.medications[selected], data, self.previous,
            )
        except (OSError, sqlite3.Error, ValueError, MedicationConflictError) as exc:
            messagebox.showerror("Could not save medication event", str(exc), parent=self)
            return
        self.destroy()
        self.owner.after_save("Medication event", self.owner.event_table, record_id)

    def close(self):
        if self.current_values() != self.initial_values:
            if not messagebox.askyesno("Discard changes", "Discard this unsaved medication event?", parent=self):
                return
        self.destroy()


class MedicationRegister(ttk.Frame):
    def __init__(self, parent, database, parse_date, center_window, brand_image=None):
        super().__init__(parent, padding=8, style="Dashboard.TFrame")
        self.database = database
        self.parse_date = parse_date
        self.center_window = center_window
        self.medications = {}
        self.events = {}
        self.loaded = False
        self.status = tk.StringVar(master=self, value="Open Medication Register to load records.")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1, minsize=160)
        self.rowconfigure(1, weight=1, minsize=160)

        register = ttk.Frame(self, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        register.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        register.columnconfigure(0, weight=1)
        register.rowconfigure(2, weight=1)
        actions = WrappingFrame(register, style="DashboardCard.TFrame", gap=8)
        actions.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        actions.add(ttk.Label(actions, text="PATIENT-ENTERED MEDICATION REGISTER", style="DashboardMuted.TLabel"))
        self.add_button = ttk.Button(actions, text="Add medication", command=self.add, style="DashboardPrimary.TButton")
        self.edit_button = ttk.Button(actions, text="Edit selected", command=self.edit, style="Dashboard.TButton")
        self.archive_button = ttk.Button(actions, text="Archive selected", command=self.archive, style="Dashboard.TButton")
        for button in (self.add_button, self.edit_button, self.archive_button,
                       ttk.Button(actions, text="Refresh", command=self.refresh, style="Dashboard.TButton")):
            actions.add(button)
        guidance = ttk.Label(
            register, text="Record prescribed information only. No treatment or dosage advice is provided.",
            style="DashboardCard.TLabel", justify="left",
        )
        guidance.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        register.bind("<Configure>", lambda event, label=guidance: label.configure(wraplength=max(1, event.width - 18)))
        self.medication_table = self.make_table(register, (
            ("name", "Medication", 180), ("strength", "Strength", 120), ("schedule", "Prescribed schedule", 210),
            ("start", "Start date", 110), ("end", "End date", 110), ("status", "Status", 90),
        ))
        events = ttk.Frame(self, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        events.grid(row=1, column=0, sticky="nsew")
        events.columnconfigure(0, weight=1)
        events.rowconfigure(2, weight=1)
        actions = WrappingFrame(events, style="DashboardCard.TFrame", gap=8)
        actions.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        actions.add(ttk.Label(actions, text="PATIENT-REPORTED MEDICATION EVENTS", style="DashboardMuted.TLabel"))
        self.record_button = ttk.Button(actions, text="Record event", command=self.record_event,
                                        style="DashboardPrimary.TButton")
        self.edit_event_button = ttk.Button(actions, text="Edit selected event", command=self.edit_event,
                                            style="Dashboard.TButton")
        for button in (self.record_button, self.edit_event_button,
                       ttk.Button(actions, text="Refresh events", command=self.refresh, style="Dashboard.TButton")):
            actions.add(button)
        guidance = ttk.Label(
            events, text="No entry does not mean a missed dose or non-compliance. Entries are not independently verified.",
            style="DashboardCard.TLabel", justify="left",
        )
        guidance.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        events.bind("<Configure>", lambda event, label=guidance: label.configure(wraplength=max(1, event.width - 18)))
        self.event_table = self.make_table(events, (
            ("date", "Date", 105), ("medication", "Medication", 180), ("status", "Reported status", 130),
            ("time", "Actual time", 100), ("notes", "Notes", 260),
        ))
        status = ttk.Label(self, textvariable=self.status, style="DashboardBrand.TLabel", font="TkDefaultFont",
                           justify="left")
        status.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        self.bind("<Configure>", lambda event: status.configure(wraplength=max(1, event.width - 18)), add="+")

    @staticmethod
    def make_table(parent, columns):
        frame = ttk.Frame(parent, style="DashboardCard.TFrame")
        frame.grid(row=2, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        table = ttk.Treeview(frame, columns=[column[0] for column in columns], show="headings", selectmode="browse",
                             style="History.Treeview")
        for key, heading, width in columns:
            table.heading(key, text=heading)
            table.column(key, width=width, minwidth=width, anchor="w")
        vertical = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        return table

    def refresh(self):
        try:
            medications, events = load_medication_workspace(self.database)
            by_id = {item.medication_id: item for item in medications}
            medication_rows = [
                (item.medication_id, (item.name, item.strength, item.schedule,
                 display_date(item.start_date), display_date(item.end_date), item.status.title()))
                for item in medications
            ]
            event_rows = [
                (event.event_id, (
                    display_date(event.event_date), by_id[event.medication_id].name,
                    STATUS_LABELS[event.reported_status], event.actual_time, event.notes.replace("\n", " / "),
                )) for event in events
            ]
        except (OSError, sqlite3.Error, ValueError, KeyError) as exc:
            self.loaded = False
            self.status.set("Could not refresh medication records; displayed entries may be out of date.")
            messagebox.showerror("Could not load medication records", str(exc), parent=self.winfo_toplevel())
            return False
        for table, rows in ((self.medication_table, medication_rows), (self.event_table, event_rows)):
            selected = table.selection()
            table.delete(*table.get_children())
            for record_id, values in rows:
                table.insert("", "end", iid=str(record_id), values=values)
            table.selection_set([item for item in selected if table.exists(item)])
        self.medications = by_id
        self.events = {event.event_id: event for event in events}
        self.loaded = True
        self.status.set(f"Loaded {len(medications)} medications and {len(events)} patient-reported events.")
        return True

    def selected_medication_id(self):
        selected = self.medication_table.selection()
        return int(selected[0]) if selected else None

    def selected_record(self, table, records, label):
        if not self.loaded:
            raise ValueError("Refresh medication records before making changes.")
        selected = table.selection()
        if not selected or int(selected[0]) not in records:
            raise ValueError(f"Select {label} first.")
        return records[int(selected[0])]

    def add(self):
        if not self.loaded:
            messagebox.showerror("Could not add medication", "Refresh medication records first.", parent=self.winfo_toplevel())
            return
        self.dialog = MedicationDialog(self)

    def edit(self):
        try:
            selected = self.selected_record(self.medication_table, self.medications, "a medication")
        except ValueError as exc:
            messagebox.showerror("Could not edit medication", str(exc), parent=self.winfo_toplevel())
            return
        self.dialog = MedicationDialog(self, selected)

    def archive(self):
        try:
            selected = self.selected_record(self.medication_table, self.medications, "a medication")
            if selected.status == "archived":
                raise ValueError("This medication is already archived. Use Edit selected to restore it.")
        except ValueError as exc:
            messagebox.showerror("Could not archive medication", str(exc), parent=self.winfo_toplevel())
            return
        if not messagebox.askyesno(
            "Archive medication", "Archive this medication? It and its reported events will remain available.",
            parent=self.winfo_toplevel(),
        ):
            return
        try:
            record_id = save_medication(self.database, MedicationInput(
                selected.name, selected.strength, selected.schedule, selected.start_date, selected.end_date, "archived",
            ), selected)
        except (OSError, sqlite3.Error, ValueError, MedicationConflictError) as exc:
            messagebox.showerror("Could not archive medication", str(exc), parent=self.winfo_toplevel())
            return
        self.after_save("Medication", self.medication_table, record_id)

    def record_event(self):
        if not self.loaded or not self.medications:
            messagebox.showerror(
                "Could not record event", "Refresh the register and add a medication first.", parent=self.winfo_toplevel()
            )
            return
        self.dialog = EventDialog(self)

    def edit_event(self):
        try:
            selected = self.selected_record(self.event_table, self.events, "a medication event")
        except ValueError as exc:
            messagebox.showerror("Could not edit event", str(exc), parent=self.winfo_toplevel())
            return
        self.dialog = EventDialog(self, selected)

    def after_save(self, label, table, record_id):
        if self.refresh():
            table.selection_set(str(record_id))
            table.see(str(record_id))
            self.status.set(f"{label} saved.")
        else:
            self.status.set(f"{label} saved, but refresh failed. Retry refresh before making changes.")
