"""Tkinter display for the blood pressure application."""

import csv
import queue
import sqlite3
import subprocess
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .omblepy_adapter import DEVICE_ADDRESS
from .readings import FIELDS
from .service import transfer_readings
from .storage import load_archive


PERIOD_DAYS = {"1 day": 1, "7 Days": 7, "30 Days": 30}
SORT_OPTIONS = ("Newest first", "Oldest first")


class ReadingDisplay:
    def __init__(self, root, folder, data_folder, database):
        self.root = root
        self.folder = tk.StringVar(value=str(folder) if folder else "")
        self.data_folder = data_folder
        self.database = database
        self.address = tk.StringVar(value=DEVICE_ADDRESS)
        self.status = tk.StringVar(value="No readings in this test yet.")
        self.selected_details = tk.StringVar(value="Select a measurement above to view its details.")
        self.selected_range = "All Readings"
        self.selected_sort = SORT_OPTIONS[0]
        self.results = queue.Queue()
        self.busy = False

        root.title("MeaTabularBP")
        root.geometry("1200x720")
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=(10, 0))
        self.tabs.add(ttk.Frame(self.tabs), text="Dashboard", state="disabled")
        history = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(history, text="Measurement History")
        for label in ("Measurement Sessions", "Statistics", "Medication Register", "Settings"):
            self.tabs.add(ttk.Frame(self.tabs), text=label, state="disabled")
        transfer = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(transfer, text="Device Transfer")
        self.tabs.select(history)

        filters = ttk.LabelFrame(history, text="Measurement date range", padding=8)
        filters.pack(fill="x")
        self.range_dropdown = ttk.Combobox(
            filters, values=(*PERIOD_DAYS, "Custom", "All Readings"), width=20, state="readonly"
        )
        self.range_dropdown.set(self.selected_range)
        self.range_dropdown.bind("<<ComboboxSelected>>", self.change_range)
        self.range_dropdown.grid(row=0, column=0, sticky="w")
        ttk.Label(filters, text="Sort:").grid(row=0, column=1, padx=(16, 5))
        self.sort_dropdown = ttk.Combobox(filters, values=SORT_OPTIONS, width=15, state="readonly")
        self.sort_dropdown.set(self.selected_sort)
        self.sort_dropdown.bind("<<ComboboxSelected>>", self.change_sort)
        self.sort_dropdown.grid(row=0, column=2, sticky="w")
        ttk.Label(filters, text="Custom dates will be available in a later stage.").grid(
            row=0, column=3, columnspan=6, padx=16, sticky="w"
        )
        ttk.Label(filters, text="From (DD/MM/YYYY):").grid(row=1, column=0, sticky="e", pady=(8, 0))
        ttk.Entry(filters, width=12, state="disabled").grid(row=1, column=1, columnspan=2, padx=5, pady=(8, 0), sticky="w")
        ttk.Button(filters, text="Calendar", state="disabled").grid(row=1, column=3, pady=(8, 0))
        ttk.Label(filters, text="To (DD/MM/YYYY):").grid(row=1, column=4, padx=(16, 5), pady=(8, 0))
        ttk.Entry(filters, width=12, state="disabled").grid(row=1, column=5, pady=(8, 0))
        ttk.Button(filters, text="Calendar", state="disabled").grid(row=1, column=6, padx=5, pady=(8, 0))
        ttk.Button(filters, text="Apply", state="disabled").grid(row=1, column=7, padx=(16, 0), pady=(8, 0))

        table_frame = ttk.Frame(history)
        table_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.table = ttk.Treeview(
            table_frame, columns=FIELDS, displaycolumns=FIELDS[:4], show="headings", selectmode="browse"
        )
        headings = ("Date and time", "Systolic (mmHg)", "Diastolic (mmHg)", "Pulse (bpm)")
        for field, heading in zip(FIELDS[:4], headings):
            self.table.heading(field, text=heading)
            self.table.column(field, width=200, anchor="center")
        self.table.bind("<<TreeviewSelect>>", self.show_selected_reading)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        navigation = ttk.Frame(history)
        navigation.pack(fill="x", pady=5)
        for label in ("First", "Previous", "Next", "Last"):
            ttk.Button(navigation, text=label, width=9, state="disabled").pack(side="left", padx=(0, 5))
        ttk.Label(navigation, text="Select a row to view its details; use the scrollbar to browse.").pack(
            side="left", padx=10
        )

        details = ttk.LabelFrame(history, text="Selected measurement (read-only)", padding=8)
        details.pack(fill="x", pady=(0, 8))
        ttk.Label(details, textvariable=self.selected_details, wraplength=1100).pack(anchor="w")

        notes = ttk.LabelFrame(history, text="Optional measurement note", padding=8)
        notes.pack(fill="x")
        ttk.Label(notes, text="Measurement notes will be available in a later stage.").pack(anchor="w")
        self.note_entry = tk.Text(notes, height=2, state="disabled")
        self.note_entry.pack(fill="x", pady=5)
        note_buttons = ttk.Frame(notes)
        note_buttons.pack(anchor="w")
        for label in ("Save Note", "Cancel Changes", "Delete Note"):
            ttk.Button(note_buttons, text=label, state="disabled").pack(side="left", padx=(0, 5))

        controls = ttk.Frame(transfer)
        controls.pack(fill="x")
        ttk.Label(
            controls,
            text="Activate the monitor's Bluetooth transfer mode, then select Device ready.",
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        ttk.Label(controls, text="Omblepy folder").grid(row=1, column=0, sticky="w")
        self.folder_entry = ttk.Entry(controls, textvariable=self.folder)
        self.folder_entry.grid(row=1, column=1, sticky="ew", padx=8)
        self.browse_button = ttk.Button(controls, text="Browse...", command=self.choose_folder)
        self.browse_button.grid(row=1, column=2)
        ttk.Label(controls, text="Bluetooth address").grid(row=2, column=0, sticky="w", pady=8)
        self.address_entry = ttk.Entry(controls, textvariable=self.address)
        self.address_entry.grid(row=2, column=1, sticky="ew", padx=8)
        self.download_button = ttk.Button(controls, text="Device ready - start transfer", command=self.start_download)
        self.download_button.grid(row=2, column=2)
        controls.columnconfigure(1, weight=1)
        ttk.Label(transfer, text="Transferred readings appear in Measurement History.").pack(anchor="w", pady=10)
        ttk.Label(root, textvariable=self.status, padding=10).pack(fill="x")

        try:
            rows = load_archive(self.database)
            shown = self.show_rows(rows)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.status.set("Could not load the readings database.")
            messagebox.showerror("Could not load readings", str(exc))
        else:
            self.status.set(f"Showing {shown} of {len(rows)} saved readings. Activate the monitor when ready.")

    def choose_folder(self):
        folder = filedialog.askdirectory(title="Select the folder containing omblepy.py")
        if folder:
            self.folder.set(folder)

    def show_rows(self, rows):
        days = PERIOD_DAYS.get(self.selected_range)
        today = date.today()
        start = today - timedelta(days=days - 1) if days is not None else None
        display_rows = []
        ordered_rows = reversed(rows) if self.selected_sort == "Newest first" else iter(rows)
        for row in ordered_rows:
            timestamp = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            if start is not None and not start <= timestamp.date() <= today:
                continue
            display_rows.append((timestamp.strftime("%d/%m/%Y %H:%M:%S"), *row[1:]))
        self.table.delete(*self.table.get_children())
        self.selected_details.set("Select a measurement above to view its details.")
        for row in display_rows:
            self.table.insert("", "end", values=row)
        return len(display_rows)

    def change_range(self, _event):
        requested = self.range_dropdown.get()
        if requested == "Custom":
            self.range_dropdown.set(self.selected_range)
            messagebox.showinfo("Custom date range", "Custom date ranges will be available in a later stage.")
            return
        if requested != "All Readings" and requested not in PERIOD_DAYS:
            self.range_dropdown.set(self.selected_range)
            messagebox.showerror("Invalid date range", f"Unrecognized measurement range: {requested}")
            return
        previous = self.selected_range
        self.selected_range = requested
        if not self.refresh_history():
            self.selected_range = previous
            self.range_dropdown.set(previous)

    def change_sort(self, _event):
        requested = self.sort_dropdown.get()
        if requested not in SORT_OPTIONS:
            self.sort_dropdown.set(self.selected_sort)
            messagebox.showerror("Invalid sort order", f"Unrecognized sort order: {requested}")
            return
        previous = self.selected_sort
        self.selected_sort = requested
        if not self.refresh_history():
            self.selected_sort = previous
            self.sort_dropdown.set(previous)

    def refresh_history(self):
        try:
            rows = load_archive(self.database)
            shown = self.show_rows(rows)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.status.set("Could not load the readings database.")
            messagebox.showerror("Could not load readings", str(exc))
            return False
        if not self.busy:
            self.status.set(f"Showing {shown} of {len(rows)} saved readings.")
        return True

    def show_selected_reading(self, _event):
        selection = self.table.selection()
        if not selection:
            self.selected_details.set("Select a measurement above to view its details.")
            return
        timestamp, systolic, diastolic, pulse, movement, irregular = self.table.item(selection[0], "values")
        self.selected_details.set(
            f"{timestamp}   |   {systolic}/{diastolic} mmHg   |   Pulse: {pulse} bpm   |   "
            f"Movement flag: {movement}   |   Irregular heartbeat flag: {irregular}"
        )

    def start_download(self):
        folder_text = self.folder.get().strip()
        address = self.address.get().strip()
        if not folder_text or not address:
            messagebox.showerror("Missing information", "Select an Omblepy folder and enter the Bluetooth address.")
            return
        folder = Path(folder_text).expanduser().resolve()
        self.busy = True
        for control in (self.folder_entry, self.browse_button, self.address_entry, self.download_button):
            control.configure(state="disabled")
        self.status.set("Reading from the monitor... This may take a minute.")

        def worker():
            try:
                result = transfer_readings(folder, self.data_folder, address, self.database)
                self.results.put((result, None))
            except (OSError, UnicodeError, csv.Error, ValueError, RuntimeError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
                self.results.put((None, str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self.check_download)

    def check_download(self):
        try:
            result, error = self.results.get_nowait()
        except queue.Empty:
            self.root.after(100, self.check_download)
            return
        self.busy = False
        for control in (self.folder_entry, self.browse_button, self.address_entry, self.download_button):
            control.configure(state="normal")
        if error is not None:
            self.status.set("Transfer or archive failed; displayed readings may be out of date.")
            messagebox.showerror("Could not read the monitor", error)
            return
        rows, added, duplicates, conflicts = result
        try:
            shown = self.show_rows(rows)
        except ValueError as exc:
            self.status.set("Readings were saved but could not be displayed.")
            messagebox.showerror("Could not display readings", str(exc))
            return
        self.status.set(
            f"Showing {shown} of {len(rows)} saved readings. Added: {added}; already stored: {duplicates}; "
            f"conflicting timestamps skipped: {conflicts}."
        )
        if conflicts:
            messagebox.showwarning(
                "Conflicting readings",
                f"{conflicts} readings had timestamps already stored with different values. "
                "The stored readings were not changed.",
            )

    def close(self):
        if self.busy:
            messagebox.showinfo("Reading in progress", "Please wait for the read to finish before closing.")
            return
        self.root.destroy()
