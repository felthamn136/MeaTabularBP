"""Tkinter display for the blood pressure application."""

import csv
import queue
import re
import sqlite3
import subprocess
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Optional, Tuple

from .date_picker import DatePicker
from .notes import NoteConflictError, NoteSnapshot, delete_note, load_note, save_note
from .omblepy_adapter import DEVICE_ADDRESS
from .readings import FIELDS
from .service import transfer_readings
from .storage import load_archive


PERIOD_DAYS = {"1 day": 1, "7 Days": 7, "30 Days": 30}
SORT_OPTIONS = ("Newest first", "Oldest first")


def parse_custom_date(value):
    value = value.strip()
    if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", value):
        raise ValueError("Enter both dates in DD/MM/YYYY format.")
    try:
        return datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError as exc:
        raise ValueError("Enter valid calendar dates in DD/MM/YYYY format.") from exc


def format_custom_date(value):
    return f"{value.day:02d}/{value.month:02d}/{value.year:04d}"


def format_device_flag(value, detected):
    value = str(value)
    if value == "1":
        return detected
    if value == "0":
        return ""
    return f"Unrecognized flag ({value})"


def create_calendar_icon(root, color):
    image = tk.PhotoImage(master=root, width=18, height=18)
    image.put(color, to=(2, 3, 16, 17))
    image.put("#ffffff", to=(3, 7, 15, 16))
    for x in (5, 11):
        image.put(color, to=(x, 1, x + 2, 5))
    for y in (9, 12):
        for x in (5, 8, 11):
            image.put(color, to=(x, y, x + 2, y + 2))
    return image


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
        self.custom_range: Optional[Tuple[date, date]] = None
        self.active_range_text = tk.StringVar(value="Active: All Readings")
        self.from_date = tk.StringVar()
        self.to_date = tk.StringVar()
        self.results = queue.Queue()
        self.busy = False
        self.note_snapshot: Optional[NoteSnapshot] = None
        self.note_item: Optional[str] = None
        self.note_timestamp: Optional[str] = None
        self.transfer_refresh_deferred = False

        self.calendar_icons = (
            create_calendar_icon(root, "#315d8a"),
            create_calendar_icon(root, "#999999"),
        )
        root.bind("<Destroy>", self.release_calendar_icons, add="+")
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
        self.history_tab = str(history)
        self.active_tab = str(history)
        self.tabs.bind("<<NotebookTabChanged>>", self.change_tab)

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
        ttk.Label(filters, textvariable=self.active_range_text).grid(
            row=0, column=3, columnspan=6, padx=16, sticky="w"
        )
        date_controls = ttk.Frame(filters)
        date_controls.grid(row=1, column=0, columnspan=9, sticky="w", pady=(8, 0))
        ttk.Label(date_controls, text="From (DD/MM/YYYY):").grid(row=0, column=0, padx=(0, 8))
        self.from_entry = ttk.Entry(date_controls, textvariable=self.from_date, width=12, state="disabled")
        self.from_entry.grid(row=0, column=1, padx=(0, 8))
        self.from_calendar_button = ttk.Button(
            date_controls, text="Choose From date", image=(self.calendar_icons[0], "disabled", self.calendar_icons[1]),
            compound="image", width=3, state="disabled", command=lambda: self.open_calendar(self.from_date),
        )
        self.from_calendar_button.grid(row=0, column=2, padx=(0, 8))
        ttk.Label(date_controls, text="To (DD/MM/YYYY):").grid(row=0, column=3, padx=(0, 8))
        self.to_entry = ttk.Entry(date_controls, textvariable=self.to_date, width=12, state="disabled")
        self.to_entry.grid(row=0, column=4, padx=(0, 8))
        self.to_calendar_button = ttk.Button(
            date_controls, text="Choose To date", image=(self.calendar_icons[0], "disabled", self.calendar_icons[1]),
            compound="image", width=3, state="disabled", command=lambda: self.open_calendar(self.to_date),
        )
        self.to_calendar_button.grid(row=0, column=5, padx=(0, 8))
        self.apply_button = ttk.Button(date_controls, text="Apply", state="disabled", command=self.apply_custom_range)
        self.apply_button.grid(row=0, column=6)

        table_frame = ttk.Frame(history)
        table_frame.pack(fill="both", expand=True, pady=(10, 0))
        display_columns = (*FIELDS[:4], "movement_status", "heartbeat_status")
        self.table = ttk.Treeview(
            table_frame, columns=(*FIELDS, "movement_status", "heartbeat_status"),
            displaycolumns=display_columns, show="headings", selectmode="browse",
        )
        headings = ("Date and time", "Systolic (mmHg)", "Diastolic (mmHg)", "Pulse (bpm)", "Movement", "Heartbeat")
        for field, heading, width in zip(display_columns, headings, (180, 130, 130, 105, 180, 220)):
            self.table.heading(field, text=heading)
            self.table.column(field, width=width, minwidth=width, anchor="center")
        self.table.bind("<<TreeviewSelect>>", self.show_selected_reading)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        horizontal_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal_scroll.set)
        horizontal_scroll.pack(side="bottom", fill="x")
        self.table.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        ttk.Label(history, text="Select a row to view its details; use the scrollbar to browse.").pack(
            anchor="w", pady=5
        )

        details = ttk.LabelFrame(history, text="Selected measurement (read-only)", padding=8)
        details.pack(fill="x", pady=(0, 8))
        ttk.Label(details, textvariable=self.selected_details, wraplength=1100).pack(anchor="w")

        notes = ttk.LabelFrame(history, text="Optional measurement note", padding=8)
        notes.pack(fill="x")
        ttk.Label(notes, text="Select a measurement to add or edit its note.").pack(anchor="w")
        self.note_entry = tk.Text(notes, height=2, state="disabled")
        self.note_entry.pack(fill="x", pady=5)
        self.note_entry.bind("<<Modified>>", self.note_modified)
        note_buttons = ttk.Frame(notes)
        note_buttons.pack(anchor="w")
        self.note_save_button = ttk.Button(note_buttons, text="Save Note", state="disabled", command=self.save_current_note)
        self.note_save_button.pack(side="left", padx=(0, 5))
        self.note_cancel_button = ttk.Button(
            note_buttons, text="Cancel Changes", state="disabled", command=self.cancel_note_changes
        )
        self.note_cancel_button.pack(side="left", padx=(0, 5))
        self.note_delete_button = ttk.Button(
            note_buttons, text="Delete Note", state="disabled", command=self.delete_current_note
        )
        self.note_delete_button.pack(side="left", padx=(0, 5))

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

    def release_calendar_icons(self, event):
        if event.widget is self.root:
            del self.calendar_icons

    def choose_folder(self):
        folder = filedialog.askdirectory(title="Select the folder containing omblepy.py")
        if folder:
            self.folder.set(folder)

    def show_rows(self, rows):
        days = PERIOD_DAYS.get(self.selected_range)
        today = date.today()
        if self.selected_range == "Custom":
            if self.custom_range is None:
                raise ValueError("A custom date range has not been applied.")
            start, end = self.custom_range
        else:
            start = today - timedelta(days=days - 1) if days is not None else None
            end = today
        display_rows = []
        ordered_rows = reversed(rows) if self.selected_sort == "Newest first" else iter(rows)
        for row in ordered_rows:
            timestamp = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            if start is not None and not start <= timestamp.date() <= end:
                continue
            display_rows.append((
                timestamp.strftime("%d/%m/%Y %H:%M:%S"), *row[1:],
                format_device_flag(row[4], "Movement detected"),
                format_device_flag(row[5], "Irregular heartbeat noted"),
            ))
        self.clear_note_editor()
        self.table.delete(*self.table.get_children())
        self.selected_details.set("Select a measurement above to view its details.")
        for row in display_rows:
            self.table.insert("", "end", values=row)
        return len(display_rows)

    def change_range(self, _event):
        requested = self.range_dropdown.get()
        if requested == "Custom":
            self.set_custom_controls(True)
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
        else:
            self.active_range_text.set(f"Active: {requested}")
        self.set_custom_controls(self.range_dropdown.get() == "Custom")

    def set_custom_controls(self, enabled):
        state = "normal" if enabled else "disabled"
        for control in (
            self.from_entry, self.to_entry, self.from_calendar_button, self.to_calendar_button, self.apply_button
        ):
            control.configure(state=state)

    def open_calendar(self, variable):
        text = variable.get().strip()
        try:
            initial = parse_custom_date(text) if text else date.today()
        except ValueError as exc:
            messagebox.showerror("Invalid date", str(exc), parent=self.root)
            return
        self.date_picker = DatePicker(
            self.root, initial, lambda selected: variable.set(format_custom_date(selected))
        )

    def apply_custom_range(self):
        try:
            start = parse_custom_date(self.from_date.get())
            end = parse_custom_date(self.to_date.get())
            if start > end:
                raise ValueError("The From date must be on or before the To date.")
        except ValueError as exc:
            messagebox.showerror("Invalid date range", str(exc), parent=self.root)
            return
        previous_range, previous_custom = self.selected_range, self.custom_range
        self.selected_range = "Custom"
        self.custom_range = (start, end)
        if not self.refresh_history():
            self.selected_range, self.custom_range = previous_range, previous_custom
            return
        self.active_range_text.set(f"Active: {format_custom_date(start)} - {format_custom_date(end)}")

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
        if not self.confirm_note_changes():
            return False
        try:
            rows = load_archive(self.database)
            shown = self.show_rows(rows)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.status.set("Could not load the readings database.")
            messagebox.showerror("Could not load readings", str(exc))
            return False
        if not self.busy:
            self.status.set(f"Showing {shown} of {len(rows)} saved readings.")
        self.transfer_refresh_deferred = False
        return True

    def show_selected_reading(self, _event):
        selection = self.table.selection()
        item = selection[0] if selection else None
        if item == self.note_item:
            return
        if not self.confirm_note_changes():
            self.restore_note_selection()
            return
        if item is None:
            self.clear_note_editor()
            self.selected_details.set("Select a measurement above to view its details.")
            return
        timestamp, systolic, diastolic, pulse, movement, irregular = self.table.item(item, "values")[:6]
        try:
            parsed = datetime.strptime(timestamp, "%d/%m/%Y %H:%M:%S")
            stored_timestamp = (
                f"{parsed.year:04d}-{parsed.month:02d}-{parsed.day:02d} "
                f"{parsed.hour:02d}:{parsed.minute:02d}:{parsed.second:02d}"
            )
            snapshot = load_note(self.database, stored_timestamp)
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("Could not load note", str(exc), parent=self.root)
            self.restore_note_selection()
            return
        self.note_item = item
        self.note_timestamp = stored_timestamp
        self.note_snapshot = snapshot
        self.set_note_text(snapshot.text)
        self.selected_details.set(
            f"{timestamp}   |   {systolic}/{diastolic} mmHg   |   Pulse: {pulse} bpm   |   "
            f"Movement flag: {movement}   |   Irregular heartbeat flag: {irregular}"
        )

    def restore_note_selection(self):
        if self.note_item and self.table.exists(self.note_item):
            self.table.selection_set(self.note_item)
        else:
            self.table.selection_remove(*self.table.selection())

    def clear_note_editor(self):
        self.note_snapshot = None
        self.note_item = None
        self.note_timestamp = None
        self.set_note_text("")

    def set_note_text(self, text):
        self.note_entry.configure(state="normal")
        self.note_entry.delete("1.0", "end")
        self.note_entry.insert("1.0", text)
        self.note_entry.edit_modified(False)
        if self.note_snapshot is None:
            self.note_entry.configure(state="disabled")
        self.update_note_buttons()

    def note_is_dirty(self):
        return self.note_snapshot is not None and self.note_entry.get("1.0", "end-1c") != self.note_snapshot.text

    def update_note_buttons(self):
        dirty = self.note_is_dirty()
        self.note_save_button.configure(state="normal" if dirty else "disabled")
        self.note_cancel_button.configure(state="normal" if dirty else "disabled")
        saved = self.note_snapshot is not None and self.note_snapshot.revision is not None
        self.note_delete_button.configure(state="normal" if saved else "disabled")

    def note_modified(self, _event):
        if self.note_entry.edit_modified():
            self.note_entry.edit_modified(False)
            self.update_note_buttons()

    def save_current_note(self):
        if self.note_snapshot is None:
            messagebox.showerror("Could not save note", "Select a measurement first.", parent=self.root)
            return False
        text = self.note_entry.get("1.0", "end-1c")
        if text == self.note_snapshot.text:
            return True
        try:
            self.note_snapshot = save_note(self.database, self.note_snapshot, text)
        except (OSError, sqlite3.Error, ValueError, NoteConflictError) as exc:
            messagebox.showerror("Could not save note", str(exc), parent=self.root)
            return False
        self.update_note_buttons()
        self.schedule_deferred_transfer_refresh()
        return True

    def cancel_note_changes(self):
        if self.note_timestamp is None:
            messagebox.showerror("Could not reload note", "Select a measurement first.", parent=self.root)
            return
        try:
            snapshot = load_note(self.database, self.note_timestamp)
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("Could not reload note", str(exc), parent=self.root)
            return
        self.note_snapshot = snapshot
        self.set_note_text(snapshot.text)
        self.schedule_deferred_transfer_refresh()

    def delete_current_note(self):
        if self.note_snapshot is None or self.note_snapshot.revision is None:
            messagebox.showerror("Could not delete note", "There is no saved note to delete.", parent=self.root)
            return
        question = "Delete the saved note?"
        if self.note_is_dirty():
            question = "Delete the saved note and discard your unsaved changes?"
        if not messagebox.askyesno("Delete note", question, parent=self.root):
            return
        try:
            self.note_snapshot = delete_note(self.database, self.note_snapshot)
        except (OSError, sqlite3.Error, ValueError, NoteConflictError) as exc:
            messagebox.showerror("Could not delete note", str(exc), parent=self.root)
            return
        self.set_note_text("")
        self.schedule_deferred_transfer_refresh()

    def confirm_note_changes(self):
        snapshot = self.note_snapshot
        if snapshot is None or not self.note_is_dirty():
            return True
        choice = messagebox.askyesnocancel(
            "Unsaved note", "Save changes to this note?\n\nYes: save. No: discard. Cancel: keep editing.",
            parent=self.root,
        )
        if choice is None:
            return False
        if choice:
            return self.save_current_note()
        self.set_note_text(snapshot.text)
        self.schedule_deferred_transfer_refresh()
        return True

    def schedule_deferred_transfer_refresh(self):
        if self.transfer_refresh_deferred:
            self.root.after_idle(self.refresh_deferred_transfer)

    def refresh_deferred_transfer(self):
        if self.transfer_refresh_deferred and not self.note_is_dirty():
            self.refresh_history()

    def change_tab(self, _event):
        selected = self.tabs.select()
        if selected == self.active_tab:
            return
        if self.active_tab == self.history_tab and not self.confirm_note_changes():
            self.tabs.select(self.active_tab)
            return
        self.active_tab = selected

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
        if self.note_is_dirty():
            self.transfer_refresh_deferred = True
            self.status.set(
                f"Transfer saved. Added: {added}; already stored: {duplicates}; "
                f"conflicting timestamps skipped: {conflicts}. History will refresh after you save or cancel the note."
            )
            if conflicts:
                messagebox.showwarning(
                    "Conflicting readings",
                    f"{conflicts} readings had timestamps already stored with different values. "
                    "The stored readings were not changed.",
                )
            return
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
        if not self.confirm_note_changes():
            return
        self.root.destroy()
