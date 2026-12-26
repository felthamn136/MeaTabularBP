"""Editable GP practice details for Settings."""

import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from .gp_details import GPDetailsConflictError, load_gp_details, parse_gp_details, save_gp_details


class GPDetailsEditor(ttk.LabelFrame):
    def __init__(self, parent, database):
        super().__init__(parent, text="General practitioner details", padding=8, style="SettingsCard.TLabelframe")
        self.database = database
        self.snapshot = None
        self.values = tuple(tk.StringVar(master=self) for _ in range(9))
        self.status = tk.StringVar(master=self, value="Open Settings to load GP details.")
        self.entries = []
        labels = (
            "General practitioner name", "Practice name", "Address line 1", "Address line 2", "Town/City", "County",
            "Postcode", "Telephone number", "Practice email address",
        )
        for row, (label, variable) in enumerate(zip(labels, self.values)):
            ttk.Label(self, text=label, style="DashboardMuted.TLabel").grid(row=row, column=0, sticky="w", padx=(0, 8), pady=1)
            entry = ttk.Entry(self, textvariable=variable, width=30, state="disabled")
            entry.grid(row=row, column=1, sticky="ew", pady=1)
            self.entries.append(entry)
            variable.trace_add("write", self.values_changed)
        self.columnconfigure(1, weight=1)
        actions = ttk.Frame(self, style="DashboardCard.TFrame")
        actions.grid(row=9, column=0, columnspan=2, sticky="w", pady=(5, 0))
        self.save_button = ttk.Button(actions, text="Save GP Details", command=self.save, state="disabled",
                                      style="DashboardPrimary.TButton")
        self.save_button.pack(side="left", padx=(0, 8))
        self.cancel_button = ttk.Button(actions, text="Cancel GP Changes", command=self.reload, state="disabled",
                                        style="Dashboard.TButton")
        self.cancel_button.pack(side="left", padx=(0, 8))
        self.reload_button = ttk.Button(actions, text="Reload GP Details", command=self.reload, style="Dashboard.TButton")
        self.reload_button.pack(side="left")
        status = ttk.Label(self, textvariable=self.status, wraplength=480, style="DashboardCard.TLabel", justify="left")
        status.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        advisory = ttk.Label(
            self,
            text="Before emailing a blood pressure report, please check that your GP practice "
                 "accepts reports by email and can receive patient-identifiable information securely.",
            wraplength=480, justify="left", style="DashboardMuted.TLabel",
        )
        advisory.grid(row=11, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self.bind("<Configure>", lambda event: (
            status.configure(wraplength=max(1, event.width - 18)),
            advisory.configure(wraplength=max(1, event.width - 18)),
        ), add="+")

    def is_dirty(self):
        if self.snapshot is None:
            return False
        saved = self.snapshot.details.values() if self.snapshot.details is not None else ("",) * 9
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
                "Unsaved GP details." if self.is_dirty()
                else "GP details saved." if self.snapshot.details is not None
                else "No GP details saved yet. All fields are optional."
            )

    def set_snapshot(self, snapshot):
        self.snapshot = snapshot
        values = snapshot.details.values() if snapshot.details is not None else ("",) * 9
        for variable, value in zip(self.values, values):
            variable.set(value)
        for entry in self.entries:
            entry.configure(state="normal")
        self.update_buttons()
        self.status.set("GP details saved." if snapshot.details is not None else "No GP details saved yet. All fields are optional.")

    def reload(self):
        try:
            snapshot = load_gp_details(self.database)
        except (OSError, sqlite3.Error, ValueError) as exc:
            if not self.is_dirty():
                self.snapshot = None
                for entry in self.entries:
                    entry.configure(state="disabled")
            self.update_buttons()
            self.status.set("Could not load GP details; any unsaved entries have been kept.")
            messagebox.showerror("Could not load GP details", str(exc), parent=self.winfo_toplevel())
            return False
        self.set_snapshot(snapshot)
        return True

    def save(self):
        if self.snapshot is None:
            messagebox.showerror("Could not save GP details", "Load the details first.", parent=self.winfo_toplevel())
            return False
        try:
            details = parse_gp_details(variable.get() for variable in self.values)
            snapshot = save_gp_details(self.database, self.snapshot, details)
        except (OSError, sqlite3.Error, ValueError, GPDetailsConflictError) as exc:
            self.status.set("Could not save GP details; your entries have been kept.")
            messagebox.showerror("Could not save GP details", str(exc), parent=self.winfo_toplevel())
            return False
        self.set_snapshot(snapshot)
        return True

    def confirm_changes(self):
        if not self.is_dirty():
            return True
        choice = messagebox.askyesnocancel(
            "Unsaved GP details",
            "Save changes to your GP practice details?\n\nYes: save. No: discard. Cancel: keep editing.",
            parent=self.winfo_toplevel(),
        )
        if choice is None:
            return False
        if choice:
            return self.save()
        self.set_snapshot(self.snapshot)
        return True
