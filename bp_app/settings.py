"""Editable personal target settings."""

import sqlite3
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .automatic_sessions import AutomaticSessionSettings, load_settings, save_settings
from .branding import create_brand_label
from .gp_details_view import GPDetailsEditor
from .personal_details_view import PersonalDetailsEditor
from .paths import create_user_backup
from .targets import TargetConflictError, load_targets, parse_targets, save_targets


class Settings(ttk.Frame):
    def __init__(self, parent, database, dark_mode, change_appearance, brand_image=None):
        super().__init__(parent, padding=12)
        self.database = database
        self.snapshot = None
        self.values = tuple(tk.StringVar(master=self) for _ in range(4))
        self.status = tk.StringVar(master=self, value="Open Settings to load personal ranges.")

        header = ttk.Frame(self)
        header.pack(fill="x", anchor="n", pady=(0, 12))
        self.brand_label = create_brand_label(header, brand_image)
        if self.brand_label is not None:
            self.brand_label.pack(side="right", anchor="ne", padx=(8, 0))
        header_content = ttk.Frame(header)
        header_content.pack(side="left", fill="both", expand=True)
        appearance = ttk.Frame(header_content)
        appearance.pack(fill="x", anchor="n", pady=(0, 10))
        self.dark_mode = tk.BooleanVar(master=self, value=dark_mode)
        self.dark_mode_button = ttk.Checkbutton(
            appearance, text="Dark mode", variable=self.dark_mode,
            command=lambda: change_appearance(self.dark_mode),
        )
        self.dark_mode_button.pack(side="left")
        ttk.Label(appearance, text="Chart accessibility colours and PDF reports are unchanged.").pack(
            side="left", padx=(12, 0)
        )
        self.backup_button = ttk.Button(appearance, text="Back up database...", command=self.backup)
        self.backup_button.pack(side="left", padx=(12, 0))

        self.personal_details = PersonalDetailsEditor(header_content, database)
        self.personal_details.pack(fill="x", anchor="n")
        lower = ttk.Frame(self)
        lower.pack(fill="x", anchor="n")
        lower.columnconfigure(0, weight=1)
        lower.columnconfigure(1, weight=1)
        self.gp_details = GPDetailsEditor(lower, database)
        self.gp_details.grid(row=0, column=0, sticky="new", padx=(0, 12))
        right = ttk.Frame(lower)
        right.grid(row=0, column=1, sticky="new")
        targets = ttk.LabelFrame(right, text="Personal blood pressure ranges", padding=8)
        targets.pack(fill="x")
        ttk.Label(
            targets, text="Enter the ranges agreed with your clinician. No default ranges are set."
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 5))
        self.entries = []
        for row, (label, variable) in enumerate(zip(
            ("Systolic lower (mmHg)", "Systolic upper (mmHg)",
             "Diastolic lower (mmHg)", "Diastolic upper (mmHg)"),
            self.values,
        ), start=1):
            ttk.Label(targets, text=label).grid(row=row, column=0, sticky="w", padx=(0, 16), pady=2)
            entry = ttk.Entry(targets, textvariable=variable, width=12, state="disabled")
            entry.grid(row=row, column=1, sticky="w", pady=2)
            self.entries.append(entry)
        actions = ttk.Frame(targets)
        actions.grid(row=5, column=0, columnspan=2, sticky="w", pady=(5, 0))
        self.save_button = ttk.Button(actions, text="Save Ranges", command=self.save, state="disabled")
        self.save_button.pack(side="left", padx=(0, 8))
        self.cancel_button = ttk.Button(actions, text="Cancel Changes", command=self.reload, state="disabled")
        self.cancel_button.pack(side="left", padx=(0, 8))
        self.reload_button = ttk.Button(actions, text="Reload Ranges", command=self.reload)
        self.reload_button.pack(side="left")
        ttk.Label(targets, textvariable=self.status).grid(row=6, column=0, columnspan=2, sticky="w", pady=(10, 0))
        for variable in self.values:
            variable.trace_add("write", self.values_changed)

        automatic = ttk.LabelFrame(right, text="Bluetooth session assignment", padding=8)
        self.automatic_frame = automatic
        automatic.pack(fill="x", pady=(8, 0))
        self.automatic_snapshot = None
        self.automatic_loaded = False
        self.automatic_enabled = tk.BooleanVar(master=self, value=False)
        self.wake_time = tk.StringVar(master=self)
        self.bed_time = tk.StringVar(master=self)
        ttk.Checkbutton(automatic, text="Automatically assign new Bluetooth readings",
                        variable=self.automatic_enabled).grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(automatic, text="Wake (HH:MM):").grid(row=1, column=0, sticky="w")
        ttk.Entry(automatic, textvariable=self.wake_time, width=8).grid(row=1, column=1, padx=(4, 12))
        ttk.Label(automatic, text="Bed (HH:MM):").grid(row=1, column=2, sticky="w")
        ttk.Entry(automatic, textvariable=self.bed_time, width=8).grid(row=1, column=3, padx=(4, 12))
        ttk.Button(automatic, text="Save", command=self.save_automatic).grid(row=1, column=4)
        self.automatic_status = tk.StringVar(master=self, value="Open Settings to load Bluetooth session settings.")
        ttk.Label(automatic, textvariable=self.automatic_status).grid(row=2, column=0, columnspan=5, sticky="w")

    def automatic_dirty(self):
        if not self.automatic_loaded:
            return False
        saved = self.automatic_snapshot
        current = (self.automatic_enabled.get(), self.wake_time.get(), self.bed_time.get())
        return current != ((saved.enabled, saved.wake_time, saved.bed_time) if saved else (False, "", ""))

    def reload_automatic(self):
        try:
            snapshot = load_settings(self.database)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.automatic_loaded = False
            self.automatic_status.set("Could not load Bluetooth settings.")
            messagebox.showerror("Could not load Bluetooth settings", str(exc), parent=self.winfo_toplevel())
            return False
        self.automatic_snapshot = snapshot
        self.automatic_enabled.set(snapshot.enabled if snapshot else False)
        self.wake_time.set(snapshot.wake_time if snapshot else "")
        self.bed_time.set(snapshot.bed_time if snapshot else "")
        self.automatic_loaded = True
        self.automatic_status.set("Bluetooth settings loaded." if snapshot else "Automatic assignment is off.")
        return True

    def save_automatic(self):
        if not self.automatic_loaded:
            messagebox.showerror("Could not save Bluetooth settings", "Load settings first.", parent=self.winfo_toplevel())
            return False
        try:
            settings = AutomaticSessionSettings(
                self.automatic_enabled.get(), self.wake_time.get().strip(), self.bed_time.get().strip()
            )
            self.automatic_snapshot = save_settings(self.database, self.automatic_snapshot, settings)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.automatic_status.set("Could not save Bluetooth settings; your entries have been kept.")
            messagebox.showerror("Could not save Bluetooth settings", str(exc), parent=self.winfo_toplevel())
            return False
        self.wake_time.set(self.automatic_snapshot.wake_time)
        self.bed_time.set(self.automatic_snapshot.bed_time)
        self.automatic_status.set("Bluetooth settings saved.")
        return True

    def backup(self):
        filename = filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(), title="Create a database backup",
            defaultextension=".sqlite3", filetypes=(("SQLite database", "*.sqlite3"),),
            initialfile=f"readings-backup-{datetime.now():%Y%m%d-%H%M%S}.sqlite3",
        )
        if not filename:
            return False
        try:
            create_user_backup(self.database, Path(filename))
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("Could not create database backup", str(exc), parent=self.winfo_toplevel())
            return False
        messagebox.showinfo(
            "Database backup created",
            "The backup was checked successfully. It contains unencrypted health data; "
            "store it securely, preferably on separate storage.",
            parent=self.winfo_toplevel(),
        )
        return True

    def is_dirty(self):
        if self.snapshot is None:
            return False
        saved = self.snapshot.targets.values() if self.snapshot.targets is not None else ("", "", "", "")
        return tuple(variable.get() for variable in self.values) != tuple(str(value) for value in saved)

    def update_buttons(self):
        dirty = self.is_dirty()
        self.save_button.configure(state="normal" if dirty else "disabled")
        self.cancel_button.configure(state="normal" if dirty else "disabled")
        self.reload_button.configure(state="disabled" if dirty else "normal")

    def values_changed(self, *_):
        self.update_buttons()
        if self.snapshot is not None:
            if self.is_dirty():
                self.status.set("Unsaved changes.")
            else:
                self.status.set("Ranges saved." if self.snapshot.targets is not None else "No ranges saved yet.")

    def set_snapshot(self, snapshot):
        self.snapshot = snapshot
        values = snapshot.targets.values() if snapshot.targets is not None else ("", "", "", "")
        for variable, value in zip(self.values, values):
            variable.set(str(value))
        for entry in self.entries:
            entry.configure(state="normal")
        self.update_buttons()
        self.status.set("Ranges saved." if snapshot.targets is not None else "No ranges saved yet.")

    def reload(self):
        try:
            snapshot = load_targets(self.database)
        except (OSError, sqlite3.Error, ValueError) as exc:
            if not self.is_dirty():
                self.snapshot = None
                for entry in self.entries:
                    entry.configure(state="disabled")
            self.update_buttons()
            self.status.set("Could not load ranges; any unsaved entries have been kept.")
            messagebox.showerror("Could not load ranges", str(exc), parent=self.winfo_toplevel())
            return False
        self.set_snapshot(snapshot)
        return True

    def open(self):
        self.personal_details.reload()
        self.gp_details.reload()
        self.reload()
        self.reload_automatic()

    def save(self):
        if self.snapshot is None:
            messagebox.showerror("Could not save ranges", "Load the ranges first.", parent=self.winfo_toplevel())
            return False
        try:
            targets = parse_targets(variable.get() for variable in self.values)
            snapshot = save_targets(self.database, self.snapshot, targets)
        except (OSError, sqlite3.Error, ValueError, TargetConflictError) as exc:
            self.status.set("Could not save ranges; your entries have been kept.")
            messagebox.showerror("Could not save ranges", str(exc), parent=self.winfo_toplevel())
            return False
        self.set_snapshot(snapshot)
        return True

    def confirm_changes(self):
        if self.is_dirty():
            choice = messagebox.askyesnocancel(
                "Unsaved ranges",
                "Save changes to your ranges?\n\nYes: save. No: discard. Cancel: keep editing.",
                parent=self.winfo_toplevel(),
            )
            if choice is None:
                return False
            if choice:
                if not self.save():
                    return False
            else:
                self.set_snapshot(self.snapshot)
        if self.automatic_dirty():
            choice = messagebox.askyesnocancel(
                "Unsaved Bluetooth settings",
                "Save changes to Bluetooth session settings?\n\nYes: save. No: discard. Cancel: keep editing.",
                parent=self.winfo_toplevel(),
            )
            if choice is None:
                return False
            if choice:
                if not self.save_automatic():
                    return False
            elif not self.reload_automatic():
                return False
        return self.personal_details.confirm_changes() and self.gp_details.confirm_changes()
