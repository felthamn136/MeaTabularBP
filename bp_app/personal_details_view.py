"""Editable patient identification details for Settings."""

import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from .personal_details import (
    PersonalDetailsConflictError, load_personal_details, parse_personal_details, save_personal_details,
)


class PersonalDetailsEditor(ttk.LabelFrame):
    def __init__(self, parent, database):
        super().__init__(parent, text="Personal details", padding=8, style="SettingsCard.TLabelframe")
        self.database = database
        self.snapshot = None
        self.values = tuple(tk.StringVar(master=self) for _ in range(11))
        self.status = tk.StringVar(master=self, value="Open Settings to load personal details.")
        self.entries = []
        self.field_labels = []
        self.compact = None
        labels = (
            "Name *", "Date of birth * (DD/MM/YYYY)", "Address line 1 *", "Address line 2",
            "Town/City *", "County", "Postcode *", "Telephone number *", "Email address",
            "CHI number (Scotland)", "Health reference number (other areas)",
        )
        for index, (label, variable) in enumerate(zip(labels, self.values)):
            row, side = index % 6, index // 6
            column = side * 2
            field_label = ttk.Label(self, text=label, style="DashboardMuted.TLabel")
            field_label.grid(row=row, column=column, sticky="w", padx=(0, 8), pady=2)
            self.field_labels.append(field_label)
            entry = ttk.Entry(self, textvariable=variable, width=30, state="disabled")
            entry.grid(row=row, column=column + 1, sticky="ew", padx=(0, 20), pady=2)
            self.entries.append(entry)
            variable.trace_add("write", self.values_changed)
        self.columnconfigure(1, weight=1)
        self.columnconfigure(3, weight=1)
        self.actions = ttk.Frame(self, style="DashboardCard.TFrame")
        self.actions.grid(row=6, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.save_button = ttk.Button(self.actions, text="Save Details", command=self.save, state="disabled",
                                      style="DashboardPrimary.TButton")
        self.save_button.pack(side="left", padx=(0, 8))
        self.cancel_button = ttk.Button(self.actions, text="Cancel Details Changes", command=self.reload, state="disabled",
                                        style="Dashboard.TButton")
        self.cancel_button.pack(side="left", padx=(0, 8))
        self.reload_button = ttk.Button(self.actions, text="Reload Details", command=self.reload, style="Dashboard.TButton")
        self.reload_button.pack(side="left")
        self.status_label = ttk.Label(self, textvariable=self.status, style="DashboardCard.TLabel", justify="left")
        self.status_label.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(5, 0))
        self.bind("<Configure>", self.reflow, add="+")

    def reflow(self, event):
        self.status_label.configure(wraplength=max(1, event.width - 18))
        compact = event.width < 1050
        if compact == self.compact:
            return
        self.compact = compact
        for index, (label, entry) in enumerate(zip(self.field_labels, self.entries)):
            row, side = (index, 0) if compact else (index % 6, index // 6)
            label.grid_configure(row=row, column=side * 2)
            entry.grid_configure(row=row, column=side * 2 + 1)
        self.columnconfigure(3, weight=0 if compact else 1)
        self.actions.grid_configure(row=11 if compact else 6, columnspan=2 if compact else 4)
        self.status_label.grid_configure(row=12 if compact else 7, columnspan=2 if compact else 4)

    def is_dirty(self):
        if self.snapshot is None:
            return False
        saved = self.snapshot.details.display_values() if self.snapshot.details is not None else ("",) * 11
        return tuple(variable.get() for variable in self.values) != saved

    def update_buttons(self):
        dirty = self.is_dirty()
        self.save_button.configure(state="normal" if dirty else "disabled")
        self.cancel_button.configure(state="normal" if dirty else "disabled")
        self.reload_button.configure(state="disabled" if dirty else "normal")

    def values_changed(self, *_):
        self.update_buttons()
        if self.snapshot is not None:
            self.status.set(
                "Unsaved personal details." if self.is_dirty()
                else "Personal details saved." if self.snapshot.details is not None
                else "No personal details saved yet. * Required."
            )

    def set_snapshot(self, snapshot):
        self.snapshot = snapshot
        values = snapshot.details.display_values() if snapshot.details is not None else ("",) * 11
        for variable, value in zip(self.values, values):
            variable.set(value)
        for entry in self.entries:
            entry.configure(state="normal")
        self.update_buttons()
        self.status.set("Personal details saved." if snapshot.details is not None else "No personal details saved yet. * Required.")

    def reload(self):
        try:
            snapshot = load_personal_details(self.database)
        except (OSError, sqlite3.Error, ValueError) as exc:
            if not self.is_dirty():
                self.snapshot = None
                for entry in self.entries:
                    entry.configure(state="disabled")
            self.update_buttons()
            self.status.set("Could not load personal details; any unsaved entries have been kept.")
            messagebox.showerror("Could not load personal details", str(exc), parent=self.winfo_toplevel())
            return False
        self.set_snapshot(snapshot)
        return True

    def save(self):
        if self.snapshot is None:
            messagebox.showerror("Could not save personal details", "Load the details first.", parent=self.winfo_toplevel())
            return False
        try:
            details = parse_personal_details(variable.get() for variable in self.values)
            snapshot = save_personal_details(self.database, self.snapshot, details)
        except (OSError, sqlite3.Error, ValueError, PersonalDetailsConflictError) as exc:
            self.status.set("Could not save personal details; your entries have been kept.")
            messagebox.showerror("Could not save personal details", str(exc), parent=self.winfo_toplevel())
            return False
        self.set_snapshot(snapshot)
        return True

    def confirm_changes(self):
        if not self.is_dirty():
            return True
        choice = messagebox.askyesnocancel(
            "Unsaved personal details",
            "Save changes to your personal details?\n\nYes: save. No: discard. Cancel: keep editing.",
            parent=self.winfo_toplevel(),
        )
        if choice is None:
            return False
        if choice:
            return self.save()
        self.set_snapshot(self.snapshot)
        return True
