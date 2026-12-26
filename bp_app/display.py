"""Tkinter display for the blood pressure application."""

import csv
import json
import queue
import re
import sqlite3
import subprocess
import threading
import uuid
from collections import deque
from datetime import date, datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk
from typing import Optional, Tuple

from PIL import Image, ImageDraw, ImageTk

from .dashboard import DEFAULT_LINE_STYLE, Dashboard, WrappingFrame
from .appearance import DARK_TEXT, Appearance, apply_current_appearance, center_window, load_dark_mode, save_dark_mode
from .csv_import_view import CSVImportDialog
from .date_picker import DatePicker, format_custom_date
from .device_connection import (
    DEFAULT_MODEL, DEVICE_MODELS, DeviceSelection, load_device_selection, save_device_selection,
    scan_bluetooth_devices, validate_device_selection,
)
from .help_view import HelpWindow
from .home_assessment_view import HomeAssessmentDialog
from .manual_entry_view import ManualEntryDialog
from .medication_view import MedicationRegister
from .monitoring_protocol_view import MonitoringProtocolDialog
from .notes import NoteConflictError, NoteSnapshot, delete_note, load_note, save_note
from .readings import FIELDS, measurement_warnings
from .report_view import ReportDialog
from .service import transfer_readings
from .session_view import MeasurementSessions
from .sessions import list_session_readings
from .settings import Settings
from .statistics_view import MeasurementStatistics
from .storage import count_unassigned_device_readings, load_archive, reading_source
from .sync_log import append_sync_error, sync_log_path
from .targets import load_targets


PERIOD_DAYS = {"1 day": 1, "7 Days": 7, "30 Days": 30}
PERIOD_OPTIONS = (*PERIOD_DAYS, "Custom", "All Readings")
DASHBOARD_PERIOD_OPTIONS = ("24 Hrs", "7 Days", "30 Days", "Custom")
SORT_OPTIONS = ("Newest first", "Oldest first")
TRANSFER_PROGRESS = object()
APP_VERSION = (Path(__file__).parent / "assets" / "app_version.txt").read_text(encoding="ascii").strip()
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", APP_VERSION):
    raise ValueError("The application version file is invalid.")


def parse_custom_date(value):
    value = value.strip()
    if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", value):
        raise ValueError("Enter both dates in DD/MM/YYYY format.")
    try:
        return datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError as exc:
        raise ValueError("Enter valid calendar dates in DD/MM/YYYY format.") from exc


def format_device_flag(value, detected):
    if value == "":
        return "Not recorded"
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


def create_navigation_icon(root, name, color):
    scale = 3
    image = Image.new("RGBA", (18 * scale, 18 * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def coords(values):
        return tuple(value * scale for value in values)

    def line(values, width=1.5):
        draw.line(coords(values), fill=color, width=round(width * scale), joint="curve")

    if name == "dashboard":
        for rectangle in ((1, 1, 7, 10), (10, 1, 16, 6), (1, 13, 7, 16), (10, 9, 16, 16)):
            draw.rounded_rectangle(coords(rectangle), radius=scale, fill=color)
    elif name == "history":
        draw.rounded_rectangle(coords((3, 1, 15, 17)), radius=2 * scale, outline=color, width=scale)
        for y in (5, 9, 13):
            line((6, y, 12, y))
    elif name == "sessions":
        draw.rounded_rectangle(coords((2, 3, 16, 16)), radius=2 * scale, outline=color, width=scale)
        line((2, 7, 16, 7))
        line((6, 1, 6, 5))
        line((12, 1, 12, 5))
        for x in (6, 11):
            draw.ellipse(coords((x, 10, x + 2, 12)), fill=color)
    elif name == "statistics":
        line((2, 2, 2, 16, 17, 16))
        for rectangle in ((5, 11, 7, 14), (9, 7, 11, 14), (13, 3, 15, 14)):
            draw.rectangle(coords(rectangle), fill=color)
    elif name == "medication":
        draw.line(coords((5, 13, 13, 5)), fill=color, width=6 * scale)
        draw.ellipse(coords((2, 10, 8, 16)), fill=color)
        draw.ellipse(coords((10, 2, 16, 8)), fill=color)
        draw.line(coords((7, 7, 11, 11)), fill=(0, 0, 0, 0), width=scale)
    elif name == "settings":
        draw.ellipse(coords((4, 4, 14, 14)), outline=color, width=2 * scale)
        for segment in ((9, 1, 9, 4), (9, 14, 9, 17), (1, 9, 4, 9), (14, 9, 17, 9),
                        (3, 3, 5, 5), (13, 13, 15, 15), (3, 15, 5, 13), (13, 5, 15, 3)):
            line(segment, width=2)
    elif name == "device":
        line((9, 1, 9, 17, 14, 13, 4, 5), width=1.5)
        line((4, 13, 14, 5, 9, 1), width=1.5)
    elif name == "help":
        draw.ellipse(coords((1, 1, 17, 17)), outline=color, width=scale)
        draw.arc(coords((5.5, 4, 12.5, 11)), start=190, end=45, fill=color, width=round(1.5 * scale))
        line((11.5, 9, 9, 11, 9, 12), width=1.5)
        draw.ellipse(coords((8.2, 13.5, 9.8, 15.1)), fill=color)
    elif name == "about":
        draw.ellipse(coords((1, 1, 17, 17)), outline=color, width=scale)
        draw.ellipse(coords((8, 4, 10, 6)), fill=color)
        line((9, 8, 9, 13), width=1.5)
    else:
        raise ValueError(f"Unknown tab icon: {name}")
    return ImageTk.PhotoImage(image.resize((18, 18), Image.Resampling.LANCZOS), master=root)


def describe_transfer_error(error, stage):
    if isinstance(error, subprocess.TimeoutExpired):
        return (
            "The transfer timed out before it finished. Check that Bluetooth is on, the monitor is nearby "
            "and in transfer mode, then try again."
        )
    if stage == "saving" and isinstance(error, (sqlite3.Error, OSError)):
        return (
            "The readings were received, but they could not be saved. Check that the data folder is accessible "
            "and not in use, then try again. Previously saved readings have not been overwritten."
        )
    if isinstance(error, PermissionError):
        return (
            "A permission problem interrupted synchronisation. Check access to the Omblepy folder and Bluetooth, "
            "then try again."
        )
    if isinstance(error, FileNotFoundError):
        return (
            "A file needed for synchronisation could not be found. Check the Omblepy folder in Device Setup, "
            "then try again."
        )
    if isinstance(error, (csv.Error, UnicodeError, ValueError)):
        return "The transferred data could not be read. Please try synchronising again and check the technical details."
    details = str(error).lower()
    if "not a valid mac address or uuid" in details:
        return "The monitor's Bluetooth address is not valid. Check the address in Device Setup and try again."
    if "modulenotfounderror" in details or "importerror" in details:
        return "A component needed for synchronisation could not be loaded. Check the Omblepy setup and dependencies."
    if "bleakdevicenotfounderror" in details or "not advertising within" in details:
        return (
            "The monitor could not be found. Check that Bluetooth is on, the monitor is nearby and in transfer mode, "
            "and its address in Device Setup is correct."
        )
    return (
        "The monitor could not be synchronised. Check that it is paired, nearby and in transfer mode, "
        "and that Bluetooth is on. If the problem continues, check the technical details."
    )


class SyncErrorDialog(tk.Toplevel):
    def __init__(self, parent, message, details, log_path, view_log, closed):
        super().__init__(parent)
        self.withdraw()
        self.transient(parent)
        self.title("Synchronisation problem")
        self.resizable(False, False)
        self.closed = closed
        self.message = message
        self.details = details
        content = ttk.Frame(self, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="We couldn't synchronise", font=("TkDefaultFont", 11, "bold")).pack(
            anchor="w", pady=(0, 10)
        )
        ttk.Label(content, text=message, wraplength=430, justify="left").pack(anchor="w")
        ttk.Label(content, text=f"Error log: {log_path}", wraplength=430, justify="left").pack(
            anchor="w", pady=(10, 0)
        )
        self.details_frame = ttk.Frame(content)
        text = tk.Text(self.details_frame, width=58, height=6, wrap="word")
        scroll = ttk.Scrollbar(self.details_frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.insert("1.0", details)
        text.configure(state="disabled")
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        actions = ttk.Frame(content)
        actions.pack(fill="x", pady=(14, 0))
        self.details_button = ttk.Button(actions, text="Show technical details", command=self.toggle_details)
        self.details_button.pack(side="left", padx=(0, 8))
        self.log_button = ttk.Button(actions, text="View error log", command=view_log)
        self.log_button.pack(side="left", padx=(0, 8))
        self.close_button = ttk.Button(actions, text="Close", command=self.close)
        self.close_button.pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self.close)
        center_window(self, parent)
        self.grab_set()

    def toggle_details(self):
        if self.details_frame.winfo_manager():
            self.details_frame.pack_forget()
            self.details_button.configure(text="Show technical details")
        else:
            self.details_frame.pack(fill="both", expand=True, pady=(10, 0), before=self.details_button.master)
            self.details_button.configure(text="Hide technical details")
        center_window(self, self.master)

    def close(self):
        self.grab_release()
        self.closed()
        self.destroy()


class SyncLogDialog(tk.Toplevel):
    def __init__(self, parent, path, text, closed):
        super().__init__(parent)
        self.withdraw()
        self.transient(parent)
        self.title("Synchronisation error log")
        self.closed = closed
        content = ttk.Frame(self, padding=12)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text=f"Most recent 200 entries: {path}", wraplength=600).pack(anchor="w", pady=(0, 6))
        body = ttk.Frame(content)
        body.pack(fill="both", expand=True)
        self.output = tk.Text(body, width=80, height=15, wrap="word")
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        self.output.insert("1.0", text)
        self.output.configure(state="disabled")
        self.output.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.close_button = ttk.Button(content, text="Close", command=self.close)
        self.close_button.pack(anchor="e", pady=(8, 0))
        self.protocol("WM_DELETE_WINDOW", self.close)
        center_window(self, parent)
        self.grab_set()

    def close(self):
        self.grab_release()
        self.closed()
        self.destroy()


class SyncDialog(tk.Toplevel):
    def __init__(self, parent, start, view_log, closed):
        super().__init__(parent)
        self.withdraw()
        self.transient(parent)
        self.title("Synchronise device")
        self.resizable(False, False)
        self.closed = closed
        self.in_progress = False
        self.status = tk.StringVar(master=self, value="When the monitor is ready, select Start synchronisation.")
        content = ttk.Frame(self, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Synchronise your blood pressure monitor", font=("TkDefaultFont", 11, "bold")).pack(
            anchor="w", pady=(0, 10)
        )
        ttk.Label(
            content,
            text="1. Make sure your monitor is paired with this computer.\n"
                 "2. Put the monitor in its Bluetooth transfer mode.\n"
                 "3. Select Start synchronisation and wait for it to finish.\n\n"
                 "To change the Bluetooth address or Omblepy folder, use Device Setup.",
            justify="left", wraplength=430,
        ).pack(anchor="w")
        self.progress = ttk.Progressbar(content, mode="determinate", maximum=4, length=430)
        self.progress.pack(fill="x", pady=(14, 8))
        ttk.Label(content, textvariable=self.status, wraplength=430, justify="left").pack(anchor="w")
        actions = ttk.Frame(content)
        actions.pack(anchor="e", pady=(14, 0))
        self.start_button = ttk.Button(actions, text="Start synchronisation", command=start)
        self.start_button.pack(side="left", padx=(0, 8))
        self.log_button = ttk.Button(actions, text="View error log", command=view_log)
        self.log_button.pack(side="left", padx=(0, 8))
        self.close_button = ttk.Button(actions, text="Close", command=self.close)
        self.close_button.pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self.close)
        center_window(self, parent)

    def begin(self):
        self.in_progress = True
        self.start_button.configure(state="disabled")
        self.log_button.configure(state="disabled")
        self.close_button.configure(state="disabled")
        self.show_stage("reading")

    def show_stage(self, stage):
        steps = {
            "reading": (1, "Reading from the monitor. Please keep it nearby; this may take a minute."),
            "saving": (2, "Readings received. Saving measurements..."),
            "updating": (3, "Readings saved. Updating the display..."),
        }
        value, message = steps[stage]
        self.progress.configure(value=value)
        self.status.set(message)

    def finish(self, message, success):
        self.progress.configure(value=4 if success else 0)
        self.in_progress = False
        self.start_button.configure(state="normal")
        self.log_button.configure(state="normal")
        self.close_button.configure(state="normal")
        self.status.set(message)

    def close(self):
        if self.in_progress:
            messagebox.showinfo(
                "Synchronisation in progress", "Please wait for synchronisation to finish.", parent=self
            )
            return
        self.closed()
        self.destroy()


class ReadingDisplay:
    def __init__(self, root, folder, data_folder, database):
        self.root = root
        self.section_heading_font = font.Font(root=root, font="TkDefaultFont")
        heading_size = self.section_heading_font.cget("size")
        self.section_heading_font.configure(
            size=heading_size + 1 if heading_size > 0 else heading_size - 2, weight="bold"
        )
        ttk.Style(root).configure("TLabelframe.Label", font=self.section_heading_font)
        self.appearance_path = database.parent / "appearance.json"
        self.appearance = Appearance(root, self.section_heading_font)
        root._appearance_controller = self.appearance
        try:
            dark_mode = load_dark_mode(self.appearance_path)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            messagebox.showerror(
                "Could not load appearance", f"Using light mode. {exc}", parent=root,
            )
            dark_mode = False
        if dark_mode:
            self.appearance.apply(True)
        self.folder = tk.StringVar(value=str(folder) if folder else "")
        self.data_folder = data_folder
        self.database = database
        self.device_selection_path = database.with_name("device.json")
        try:
            _, saved_device = load_device_selection(self.device_selection_path)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
            messagebox.showerror(
                "Could not load device settings",
                f"Select and connect your monitor again. {exc}", parent=root,
            )
            saved_device = None
        initial_model = saved_device.model if saved_device else DEFAULT_MODEL
        initial_address = saved_device.address if saved_device else ""
        self.model_labels = {f"{model} - {name}": model for model, name in DEVICE_MODELS.items()}
        self.model_label = tk.StringVar(value=next(
            label for label, model in self.model_labels.items() if model == initial_model
        ))
        self.address = tk.StringVar(value=initial_address)
        self.device_name = tk.StringVar(value=saved_device.name if saved_device else "")
        self.selected_device_address = saved_device.address if saved_device else None
        self.address.trace_add("write", self.device_address_changed)
        self.device_status = tk.StringVar(value=(
            "Saved monitor loaded. Verify it is ready, then connect."
            if saved_device else "Select a model and monitor, then connect and save."
        ))
        self.discovered_devices = ()
        self.scan_results = queue.Queue()
        self.scanning = False
        self.pending_device = None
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
        self.sync_dialog: Optional[SyncDialog] = None
        self.sync_error_dialog: Optional[SyncErrorDialog] = None
        self.sync_log_dialog: Optional[SyncLogDialog] = None
        self.manual_entry_dialog = None
        self.csv_import_dialog = None
        self.assessment_dialog = None
        self.monitoring_protocol_dialog = None
        self.help_window = None
        self.download_stage = "reading"
        self.note_snapshot: Optional[NoteSnapshot] = None
        self.note_item: Optional[str] = None
        self.note_timestamp: Optional[str] = None
        self.transfer_refresh_deferred = False

        self.calendar_icons = (
            create_calendar_icon(root, "#315d8a"),
            create_calendar_icon(root, "#999999"),
        )
        self.tab_icons = {}
        self.help_icons = (
            create_navigation_icon(root, "help", "#315d8a"),
            create_navigation_icon(root, "help", DARK_TEXT),
        )
        root.bind("<Destroy>", self.release_icons, add="+")
        root.title("MeaTabularBP")
        root.geometry("1280x720")
        root.protocol("WM_DELETE_WINDOW", self.close)

        toolbar = ttk.Frame(root, style="Dashboard.TFrame")
        toolbar.pack(fill="x", padx=10, pady=(8, 0))
        self.brand_title = ttk.Label(toolbar, text="Mea Tabula", style="DashboardBrand.TLabel")
        self.brand_title.pack(side="left")
        self.help_button = ttk.Button(
            toolbar, text="Help", image=self.help_icons[self.appearance.dark], compound="image",
            command=self.open_help, style="Dashboard.TButton",
        )
        self.help_button.pack(side="right")
        self.tabs = ttk.Notebook(root, style="App.TNotebook")
        self.tabs.pack(fill="both", expand=True, padx=10, pady=(4, 0))
        self.dashboard = Dashboard(
            self.tabs, DASHBOARD_PERIOD_OPTIONS, self.calendar_icons, self.open_calendar,
            lambda: load_archive(self.database), parse_custom_date, format_custom_date,
            lambda: load_targets(self.database).targets,
            lambda period: list_session_readings(self.database, period),
            self.open_sync, lambda: self.tabs.select(self.statistics), self.open_report, self.open_manual_entry,
            self.open_csv_import, self.open_assessment, self.open_monitoring_protocol,
        )
        self.add_icon_tab(self.dashboard, "Dashboard", "dashboard")
        history = ttk.Frame(self.tabs, padding=8, style="Dashboard.TFrame")
        self.add_icon_tab(history, "Measurement History", "history")
        self.measurement_sessions = MeasurementSessions(
            self.tabs, self.database, self.open_calendar, parse_custom_date, self.calendar_icons,
            self.dashboard.brand_image,
        )
        self.add_icon_tab(self.measurement_sessions, "Measurement Sessions", "sessions")
        self.statistics = MeasurementStatistics(
            self.tabs, self.load_statistics_measurements, self.dashboard.brand_image,
        )
        self.add_icon_tab(self.statistics, "Statistics", "statistics")
        self.medication_register = MedicationRegister(
            self.tabs, self.database, parse_custom_date, center_window, self.dashboard.brand_image,
        )
        self.add_icon_tab(self.medication_register, "Medication Register", "medication")
        self.settings = Settings(
            self.tabs, self.database, self.appearance.dark, self.change_appearance, self.dashboard.brand_image,
        )
        self.add_icon_tab(self.settings, "Settings", "settings")
        transfer = ttk.Frame(self.tabs, padding=8, style="Dashboard.TFrame")
        self.add_icon_tab(transfer, "Device Setup", "device")
        self.about = ttk.Frame(self.tabs, padding=8, style="Dashboard.TFrame")
        self.add_icon_tab(self.about, "About", "about")
        self.build_about()
        self.tabs.select(self.dashboard)
        self.history_tab = str(history)
        self.active_tab = str(self.dashboard)
        self.tabs.bind("<<NotebookTabChanged>>", self.change_tab)

        filters = ttk.Frame(history, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        filters.pack(fill="x", pady=(0, 4))
        filter_row = WrappingFrame(filters, style="DashboardCard.TFrame")
        filter_row.pack(fill="x")
        period_group = ttk.Frame(filter_row, style="DashboardCard.TFrame")
        ttk.Label(period_group, text="Period", style="DashboardMuted.TLabel").pack(side="left", padx=(0, 5))
        self.range_dropdown = ttk.Combobox(
            period_group, values=PERIOD_OPTIONS, width=16, state="readonly"
        )
        self.range_dropdown.set(self.selected_range)
        self.range_dropdown.bind("<<ComboboxSelected>>", self.change_range)
        self.range_dropdown.pack(side="left")
        filter_row.add(period_group)
        sort_group = ttk.Frame(filter_row, style="DashboardCard.TFrame")
        ttk.Label(sort_group, text="Sort", style="DashboardMuted.TLabel").pack(side="left", padx=(0, 5))
        self.sort_dropdown = ttk.Combobox(sort_group, values=SORT_OPTIONS, width=15, state="readonly")
        self.sort_dropdown.set(self.selected_sort)
        self.sort_dropdown.bind("<<ComboboxSelected>>", self.change_sort)
        self.sort_dropdown.pack(side="left")
        filter_row.add(sort_group)
        filter_row.add(ttk.Label(filter_row, textvariable=self.active_range_text, style="DashboardCard.TLabel"))
        self.active_range_text.trace_add("write", lambda *_args: filter_row.schedule_layout())
        self.history_custom_dates = WrappingFrame(filters, style="DashboardCard.TFrame")
        from_group = ttk.Frame(self.history_custom_dates, style="DashboardCard.TFrame")
        ttk.Label(from_group, text="From (DD/MM/YYYY):", style="DashboardMuted.TLabel").pack(side="left", padx=(0, 5))
        self.from_entry = ttk.Entry(from_group, textvariable=self.from_date, width=12, state="disabled")
        self.from_entry.pack(side="left", padx=(0, 5))
        self.from_calendar_button = ttk.Button(
            from_group, text="Choose From date", image=(self.calendar_icons[0], "disabled", self.calendar_icons[1]),
            compound="image", width=3, state="disabled",
            command=lambda: self.open_calendar(self.from_date, self.from_calendar_button),
        )
        self.from_calendar_button.pack(side="left")
        self.history_custom_dates.add(from_group)
        to_group = ttk.Frame(self.history_custom_dates, style="DashboardCard.TFrame")
        ttk.Label(to_group, text="To (DD/MM/YYYY):", style="DashboardMuted.TLabel").pack(side="left", padx=(0, 5))
        self.to_entry = ttk.Entry(to_group, textvariable=self.to_date, width=12, state="disabled")
        self.to_entry.pack(side="left", padx=(0, 5))
        self.to_calendar_button = ttk.Button(
            to_group, text="Choose To date", image=(self.calendar_icons[0], "disabled", self.calendar_icons[1]),
            compound="image", width=3, state="disabled",
            command=lambda: self.open_calendar(self.to_date, self.to_calendar_button),
        )
        self.to_calendar_button.pack(side="left")
        self.history_custom_dates.add(to_group)
        self.apply_button = ttk.Button(
            self.history_custom_dates, text="Apply", state="disabled", command=self.apply_custom_range,
            style="Dashboard.TButton",
        )
        self.history_custom_dates.add(self.apply_button)

        notes = ttk.Frame(history, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        notes.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Label(notes, text="OPTIONAL MEASUREMENT NOTE", style="DashboardMuted.TLabel").pack(anchor="w")
        self.note_entry = tk.Text(notes, height=3, state="disabled")
        self.note_entry.pack(fill="x", pady=5)
        self.note_entry.bind("<<Modified>>", self.note_modified)
        note_buttons = ttk.Frame(notes, style="DashboardCard.TFrame")
        note_buttons.pack(anchor="w")
        self.note_save_button = ttk.Button(note_buttons, text="Save Note", state="disabled", command=self.save_current_note,
                                           style="DashboardPrimary.TButton")
        self.note_save_button.pack(side="left", padx=(0, 8))
        self.note_cancel_button = ttk.Button(
            note_buttons, text="Cancel Changes", state="disabled", command=self.cancel_note_changes,
            style="Dashboard.TButton",
        )
        self.note_cancel_button.pack(side="left", padx=(0, 8))
        self.note_delete_button = ttk.Button(
            note_buttons, text="Delete Note", state="disabled", command=self.delete_current_note,
            style="Dashboard.TButton",
        )
        self.note_delete_button.pack(side="left")

        details = ttk.Frame(history, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        details.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Label(details, text="SELECTED MEASUREMENT (READ-ONLY)", style="DashboardMuted.TLabel").pack(anchor="w")
        details_label = ttk.Label(details, textvariable=self.selected_details, style="DashboardCard.TLabel", justify="left")
        details_label.pack(fill="x")
        details.bind("<Configure>", lambda event: details_label.configure(wraplength=max(1, event.width - 18)))

        table_frame = ttk.Frame(history, padding=(8, 6), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        table_frame.pack(fill="both", expand=True, pady=(2, 0))
        ttk.Label(table_frame, text="MEASUREMENTS", style="DashboardMuted.TLabel").pack(anchor="w")
        display_columns = (*FIELDS[:4], "movement_status", "heartbeat_status")
        self.table = ttk.Treeview(
            table_frame, columns=(*FIELDS, "movement_status", "heartbeat_status"),
            displaycolumns=display_columns, show="headings", selectmode="browse", style="History.Treeview",
        )
        headings = ("Date and time", "Systolic (mmHg)", "Diastolic (mmHg)", "Pulse (bpm)", "Movement", "Heartbeat")
        for field, heading, width in zip(display_columns, headings, (180, 130, 130, 105, 180, 220)):
            self.table.heading(field, text=heading)
            self.table.column(field, width=width, minwidth=width, anchor="center")
        self.table.bind("<<TreeviewSelect>>", self.show_selected_reading)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        horizontal_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal_scroll.set)
        horizontal_scroll.pack(side="bottom", fill="x", pady=(2, 0))
        self.table.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        controls = ttk.Frame(transfer, padding=(10, 8), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        controls.pack(fill="x", pady=(0, 8))
        ttk.Label(controls, text="DEVICE CONNECTION", style="DashboardMuted.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 5))
        transfer_intro = ttk.Label(
            controls,
            text="Choose your monitor model and put the paired device in Bluetooth transfer mode. "
                 "Other models are supported by Omblepy but have not been tested in this app.",
            wraplength=950, justify="left", style="DashboardCard.TLabel",
        )
        transfer_intro.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        ttk.Label(controls, text="Monitor model", style="DashboardMuted.TLabel").grid(row=2, column=0, sticky="w")
        self.model_dropdown = ttk.Combobox(
            controls, textvariable=self.model_label, values=tuple(self.model_labels), state="readonly",
        )
        self.model_dropdown.grid(row=2, column=1, sticky="ew", padx=8)
        self.model_dropdown.bind("<<ComboboxSelected>>", self.device_model_changed)
        self.scan_button = ttk.Button(controls, text="Find nearby devices", command=self.start_device_scan,
                                      style="Dashboard.TButton")
        self.scan_button.grid(row=2, column=2, sticky="ew")
        ttk.Label(controls, text="Nearby devices", style="DashboardMuted.TLabel").grid(
            row=3, column=0, sticky="w", pady=(8, 0))
        self.nearby_dropdown = ttk.Combobox(controls, state="disabled")
        self.nearby_dropdown.grid(row=3, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=(8, 0))
        self.nearby_dropdown.bind("<<ComboboxSelected>>", self.select_discovered_device)
        ttk.Label(controls, text="Bluetooth address", style="DashboardMuted.TLabel").grid(
            row=4, column=0, sticky="w", pady=8)
        self.address_entry = ttk.Entry(controls, textvariable=self.address)
        self.address_entry.grid(row=4, column=1, sticky="ew", padx=8)
        self.forget_device_button = ttk.Button(controls, text="Forget saved device", command=self.forget_device,
                                               style="Dashboard.TButton")
        self.forget_device_button.grid(row=4, column=2, sticky="ew")
        ttk.Label(controls, text="Device name", style="DashboardMuted.TLabel").grid(row=5, column=0, sticky="w")
        device_name_label = ttk.Label(controls, textvariable=self.device_name, style="DashboardCard.TLabel",
                                      wraplength=400, justify="left")
        device_name_label.grid(row=5, column=1, sticky="ew", padx=8)
        device_name_label.bind("<Configure>", lambda event: device_name_label.configure(
            wraplength=max(1, event.width)), add="+")
        ttk.Label(controls, text="Omblepy folder", style="DashboardMuted.TLabel").grid(
            row=6, column=0, sticky="w", pady=(8, 0))
        self.folder_entry = ttk.Entry(controls, textvariable=self.folder)
        self.folder_entry.grid(row=6, column=1, sticky="ew", padx=8, pady=(8, 0))
        self.browse_button = ttk.Button(controls, text="Browse...", command=self.choose_folder,
                                        style="Dashboard.TButton")
        self.browse_button.grid(row=6, column=2, sticky="ew", pady=(8, 0))
        self.download_button = ttk.Button(
            controls, text="Connect and save device", command=lambda: self.start_download(save_device=True),
            style="DashboardPrimary.TButton",
        )
        self.download_button.grid(row=7, column=2, sticky="ew", pady=(10, 0))
        device_status_label = ttk.Label(
            controls, textvariable=self.device_status, wraplength=700, justify="left", style="DashboardCard.TLabel",
        )
        device_status_label.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        device_status_label.bind("<Configure>", lambda event: device_status_label.configure(
            wraplength=max(1, event.width)), add="+")
        controls.bind("<Configure>", lambda event: transfer_intro.configure(
            wraplength=max(1, event.width - 22)), add="+")
        controls.columnconfigure(1, weight=1)
        safety = ttk.Frame(transfer, padding=(10, 8), style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        safety.pack(fill="x")
        ttk.Label(safety, text="BEFORE CONNECTING", style="DashboardMuted.TLabel").pack(anchor="w", pady=(0, 5))
        safety_guidance = ttk.Label(
            safety,
            text="Select your device carefully: nearby names do not prove the model. The app does not pair devices "
                 "or change monitor settings. It imports user 1 readings into this person's database; "
                 "do not connect another person's monitor.",
            wraplength=950, justify="left", style="DashboardCard.TLabel",
        )
        safety_guidance.pack(fill="x")
        safety.bind("<Configure>", lambda event: safety_guidance.configure(
            wraplength=max(1, event.width - 22)), add="+")
        ttk.Label(root, textvariable=self.status, padding=10).pack(fill="x")
        apply_current_appearance(root)

        try:
            rows = load_archive(self.database)
            shown = self.show_rows(rows)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.status.set("Could not load the readings database.")
            self.dashboard.summary_text.set("Could not load readings. Reopen Dashboard to retry.")
            self.dashboard.target_status.set("Personal ranges unavailable; reopen Dashboard to retry.")
            messagebox.showerror("Could not load readings", str(exc), parent=self.root)
        else:
            self.status.set(f"Showing {shown} of {len(rows)} saved readings. Activate the monitor when ready.")
            self.dashboard.refresh()

    def add_icon_tab(self, frame, text, name):
        icons = (
            create_navigation_icon(self.root, name, "#315d8a"), create_navigation_icon(self.root, name, DARK_TEXT),
        )
        self.tab_icons[str(frame)] = icons
        self.tabs.add(frame, text=text, image=icons[self.appearance.dark], compound="left")

    def build_about(self):
        card = ttk.Frame(self.about, padding=20, style="DashboardCard.TFrame", relief="solid", borderwidth=1)
        card.pack(fill="x")
        header = ttk.Frame(card, style="DashboardCard.TFrame")
        header.pack(fill="x", pady=(0, 14))
        self.about_icon = ttk.Label(
            header, image=self.tab_icons[str(self.about)][self.appearance.dark], style="DashboardCard.TLabel",
        )
        self.about_icon.pack(side="left", anchor="n", padx=(0, 12))
        heading = ttk.Frame(header, style="DashboardCard.TFrame")
        heading.pack(side="left", fill="x", expand=True)
        ttk.Label(heading, text="About Mea Tabula", style="DashboardCard.TLabel",
                  font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
        ttk.Label(heading, text="Application information", style="DashboardMuted.TLabel").pack(anchor="w")
        ttk.Separator(card).pack(fill="x", pady=(0, 14))

        def section(title, text, *, bold=False):
            ttk.Label(card, text=title, style="DashboardMuted.TLabel").pack(anchor="w")
            options = {"font": ("TkDefaultFont", 11, "bold")} if bold else {}
            label = ttk.Label(card, text=text, style="DashboardCard.TLabel", justify="left", **options)
            label.pack(anchor="w", fill="x", pady=(3, 12))
            return label

        section("APPLICATION", "Mea Tabula", bold=True)
        description = ttk.Label(
            card, text="Mea Tabula helps you record, store and report your home blood pressure readings "
                       "in one easy-to-use application.",
            style="DashboardCard.TLabel", justify="left",
        )
        description.pack(anchor="w", fill="x", pady=(0, 16))
        section("VERSION", APP_VERSION)
        credit = section("DESIGN AND DEVELOPMENT", "Designed by Neil Feltham and developed with AI assistance.")
        disclaimer = ttk.Label(
            card, text="For record keeping and information only; not a substitute for professional medical advice.",
            style="DashboardMuted.TLabel", justify="left",
        )
        disclaimer.pack(anchor="w", fill="x")

        def wrap_text(event):
            for label in (description, credit, disclaimer):
                label.configure(wraplength=max(1, event.width - 42))

        card.bind("<Configure>", wrap_text, add="+")

    def update_navigation_icons(self, dark):
        for tab, icons in self.tab_icons.items():
            self.tabs.tab(tab, image=icons[dark])
        self.help_button.configure(image=self.help_icons[dark])
        self.about_icon.configure(image=self.tab_icons[str(self.about)][dark])

    def release_icons(self, event):
        if event.widget is self.root:
            del self.calendar_icons
            del self.tab_icons
            del self.help_icons

    def choose_folder(self):
        folder = filedialog.askdirectory(parent=self.root, title="Select the folder containing omblepy.py")
        if folder:
            self.folder.set(folder)

    def filter_history_rows(self, rows):
        days = PERIOD_DAYS.get(self.selected_range)
        today = date.today()
        if self.selected_range == "Custom":
            if self.custom_range is None:
                raise ValueError("A custom date range has not been applied.")
            start, end = self.custom_range
        else:
            start = today - timedelta(days=days - 1) if days is not None else None
            end = today
        for row in rows:
            timestamp = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            if start is not None and not start <= timestamp.date() <= end:
                continue
            yield row, timestamp

    def load_statistics_measurements(self):
        rows = [row for row, _ in self.filter_history_rows(load_archive(self.database))]
        if self.selected_range == "Custom":
            start, end = self.custom_range
            period = f"{format_custom_date(start)} - {format_custom_date(end)}"
        else:
            period = "All measurements" if self.selected_range == "All Readings" else self.selected_range
        return rows, period

    def show_rows(self, rows):
        display_rows = []
        ordered_rows = reversed(rows) if self.selected_sort == "Newest first" else iter(rows)
        for row, timestamp in self.filter_history_rows(ordered_rows):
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
            messagebox.showerror("Invalid date range", f"Unrecognized measurement range: {requested}", parent=self.root)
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
        if enabled:
            if not self.history_custom_dates.winfo_manager():
                self.history_custom_dates.pack(fill="x", pady=(6, 0))
            self.history_custom_dates.schedule_layout()
        else:
            self.history_custom_dates.pack_forget()

    def open_report(self, assessment=None, parent=None):
        parent = self.root if parent is None else parent
        self.report_dialog = ReportDialog(
            parent, self.database, parse_custom_date, center_window, self.calendar_icons,
            self.dashboard.palette_name, DEFAULT_LINE_STYLE, self.dashboard.active_display_mode,
            assessment,
            daily_averages=self.dashboard.show_daily_averages.get(),
            show_ranges=self.dashboard.show_target_bands.get(),
        )
        if parent is not self.root:
            report = self.report_dialog
            report.bind(
                "<Destroy>",
                lambda event: parent.grab_set() if event.widget is report and parent.winfo_exists() else None,
                add="+",
            )

    def open_assessment(self):
        if self.assessment_dialog is not None and self.assessment_dialog.winfo_exists():
            self.assessment_dialog.lift()
            return
        self.assessment_dialog = HomeAssessmentDialog(
            self.root, self.database, parse_custom_date, center_window, self.calendar_icons, self.open_report,
        )

    def open_monitoring_protocol(self):
        if self.monitoring_protocol_dialog is not None and self.monitoring_protocol_dialog.winfo_exists():
            self.monitoring_protocol_dialog.lift()
            return
        self.monitoring_protocol_dialog = MonitoringProtocolDialog(self.root, center_window)

    def change_appearance(self, variable):
        previous = self.appearance.dark
        selected = variable.get()
        try:
            self.appearance.apply(selected)
            self.update_navigation_icons(selected)
            save_dark_mode(self.appearance_path, selected)
        except (OSError, tk.TclError) as exc:
            self.appearance.apply(previous)
            self.update_navigation_icons(previous)
            variable.set(previous)
            messagebox.showerror("Could not save appearance", str(exc), parent=self.root)

    def open_manual_entry(self):
        if self.manual_entry_dialog is not None and self.manual_entry_dialog.winfo_exists():
            self.manual_entry_dialog.lift()
            return
        self.manual_entry_dialog = ManualEntryDialog(
            self.root, self.database, parse_custom_date, center_window, self.manual_entries_saved, self.calendar_icons,
        )

    def manual_entries_saved(self, _count):
        if self.note_is_dirty():
            self.transfer_refresh_deferred = True
            self.status.set("Manual measurements saved. History will refresh after you save or cancel the note.")
        else:
            self.refresh_history()
        self.dashboard.refresh()

    def open_csv_import(self):
        if self.csv_import_dialog is not None and self.csv_import_dialog.winfo_exists():
            self.csv_import_dialog.lift()
            return
        self.csv_import_dialog = CSVImportDialog(
            self.root, self.database, center_window, self.csv_import_saved,
        )

    def csv_import_saved(self, _count):
        if self.note_is_dirty():
            self.transfer_refresh_deferred = True
            self.status.set("CSV measurements imported. History will refresh after you save or cancel the note.")
        else:
            self.refresh_history()
        self.dashboard.refresh()

    def open_calendar(self, variable, anchor):
        text = variable.get().strip()
        try:
            initial = parse_custom_date(text) if text else date.today()
        except ValueError as exc:
            messagebox.showerror("Invalid date", str(exc), parent=self.root)
            return
        self.date_picker = DatePicker(
            self.root, initial, lambda selected: variable.set(format_custom_date(selected)), anchor,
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
            messagebox.showerror("Invalid sort order", f"Unrecognized sort order: {requested}", parent=self.root)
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
            messagebox.showerror("Could not load readings", str(exc), parent=self.root)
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
            source = reading_source(self.database, stored_timestamp)
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("Could not load note", str(exc), parent=self.root)
            self.restore_note_selection()
            return
        self.note_item = item
        self.note_timestamp = stored_timestamp
        self.note_snapshot = snapshot
        self.set_note_text(snapshot.text)
        prefix = f"{timestamp}   |   {systolic}/{diastolic} mmHg   |   Pulse: {pulse} bpm   |   "
        if source == "manual":
            self.selected_details.set(prefix + "Manually entered   |   Device flags: not recorded")
        else:
            source_label = "CSV import   |   " if source == "csv" else ""
            self.selected_details.set(
                prefix + source_label + f"Movement flag: {movement if movement != '' else 'Not recorded'}   |   "
                f"Irregular heartbeat flag: {irregular if irregular != '' else 'Not recorded'}"
            )
        warnings = measurement_warnings(systolic, diastolic, pulse)
        if warnings:
            self.selected_details.set(
                self.selected_details.get() + "   |   Check values: " + " ".join(warnings)
                + " Verify the original; this is not a diagnosis."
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
        if self.active_tab == str(self.settings) and not self.settings.confirm_changes():
            self.tabs.select(self.active_tab)
            return
        self.active_tab = selected
        if selected == str(self.dashboard):
            self.dashboard.refresh()
        elif selected == str(self.measurement_sessions):
            self.measurement_sessions.refresh()
        elif selected == str(self.statistics):
            self.statistics.refresh()
        elif selected == str(self.medication_register):
            self.medication_register.refresh()
        elif selected == str(self.settings):
            self.settings.open()

    def open_help(self):
        if self.help_window is not None and self.help_window.winfo_exists():
            self.help_window.deiconify()
            self.help_window.lift()
        else:
            self.help_window = HelpWindow(self.root)

    def device_address_changed(self, *_args):
        if self.selected_device_address and self.address.get().strip().casefold() != (
            self.selected_device_address.casefold()
        ):
            self.device_name.set("")
            self.selected_device_address = None
            self.device_status.set("Address changed. Confirm the monitor before connecting.")

    def device_model_changed(self, _event=None):
        self.device_status.set("Model changed. Confirm the monitor and address before connecting.")

    def start_device_scan(self):
        if self.busy:
            messagebox.showinfo("Device operation in progress", "Please wait for it to finish.", parent=self.root)
            return
        self.scanning = True
        self.discovered_devices = ()
        self.nearby_dropdown.set("")
        self.nearby_dropdown.configure(values=())
        self.set_download_busy(True)
        self.device_status.set("Searching for nearby Bluetooth devices. Keep the monitor in transfer mode.")

        def worker():
            try:
                self.scan_results.put((scan_bluetooth_devices(), None))
            except (OSError, ValueError, TypeError, RuntimeError) as exc:
                self.scan_results.put((None, exc.with_traceback(None)))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self.check_device_scan)

    def check_device_scan(self):
        try:
            devices, error = self.scan_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self.check_device_scan)
            return
        self.scanning = False
        if error is not None:
            self.set_download_busy(False)
            self.device_status.set("Bluetooth search failed. Check Bluetooth and try again.")
            messagebox.showerror("Could not search for devices", str(error), parent=self.root)
            return
        self.discovered_devices = devices
        self.nearby_dropdown.configure(values=tuple(
            f"{device.name or 'Unnamed device'} ({device.address})" for device in devices
        ))
        self.set_download_busy(False)
        if devices:
            self.device_status.set(
                "Choose your monitor from nearby devices. Confirm its model and address before connecting."
            )
        else:
            self.device_status.set(
                "No nearby devices found. Check Bluetooth and transfer mode, then search again or enter an address."
            )

    def select_discovered_device(self, _event=None):
        index = self.nearby_dropdown.current()
        if index < 0 or index >= len(self.discovered_devices):
            return
        device = self.discovered_devices[index]
        self.address.set(device.address)
        self.selected_device_address = device.address
        self.device_name.set(device.name)
        self.device_status.set("Confirm this is your monitor, then select Connect and save device.")

    def forget_device(self):
        if not messagebox.askyesno(
            "Forget saved device",
            "Remove the saved monitor name and address from this application?",
            parent=self.root,
        ):
            return
        try:
            save_device_selection(self.device_selection_path, None)
        except (OSError, UnicodeError, ValueError) as exc:
            messagebox.showerror("Could not forget device", str(exc), parent=self.root)
            return
        self.address.set("")
        self.device_name.set("")
        self.selected_device_address = None
        self.device_status.set("Saved monitor removed. Select a model and monitor to connect again.")

    def open_sync(self):
        if self.scanning:
            messagebox.showinfo("Bluetooth search in progress", "Please wait for the search to finish.", parent=self.root)
            return
        if self.sync_dialog is not None:
            self.sync_dialog.lift()
            return
        self.sync_dialog = SyncDialog(self.root, self.start_download, self.show_sync_log, self.clear_sync_dialog)
        if self.busy:
            self.sync_dialog.begin()
            self.sync_dialog.show_stage(self.download_stage)

    def clear_sync_dialog(self):
        self.sync_dialog = None

    def show_sync_error(self, message, error, stage):
        try:
            path = append_sync_error(self.database, stage, error, message)
        except (OSError, UnicodeError, ValueError) as log_error:
            path = sync_log_path(self.database)
            message += f"\n\nThe error log could not be written: {log_error}"
        self.sync_error_dialog = SyncErrorDialog(
            self.root, message, str(error) or type(error).__name__, path, self.show_sync_log, self.clear_sync_error
        )

    def clear_sync_error(self):
        self.sync_error_dialog = None
        if self.sync_dialog is not None:
            self.sync_dialog.lift()
            self.sync_dialog.focus_set()

    def show_sync_log(self):
        if self.sync_log_dialog is not None:
            self.sync_log_dialog.lift()
            return
        path = sync_log_path(self.database)
        try:
            with path.open("r", encoding="utf-8") as log:
                text = "".join(deque(log, maxlen=200))
            if not text:
                text = "No synchronisation errors have been recorded."
        except FileNotFoundError:
            text = "No synchronisation errors have been recorded."
        except (OSError, UnicodeError) as exc:
            text = f"Could not read the error log: {exc}"
        self.sync_log_dialog = SyncLogDialog(self.root, path, text, self.clear_sync_log)

    def clear_sync_log(self):
        self.sync_log_dialog = None
        if self.sync_error_dialog is not None and self.sync_error_dialog.winfo_exists():
            self.sync_error_dialog.grab_set()
            self.sync_error_dialog.lift()
            self.sync_error_dialog.focus_set()
        elif self.sync_dialog is not None:
            self.sync_dialog.lift()
            self.sync_dialog.focus_set()

    def set_download_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for control in (
            self.folder_entry, self.browse_button, self.address_entry, self.download_button,
            self.scan_button, self.forget_device_button,
        ):
            control.configure(state=state)
        self.model_dropdown.configure(state="disabled" if busy else "readonly")
        self.nearby_dropdown.configure(state="readonly" if not busy and self.discovered_devices else "disabled")
        self.dashboard.sync_button.configure(state=state)

    def start_download(self, *, save_device=False):
        if self.busy:
            messagebox.showinfo(
                "Reading in progress", "Please wait for the current transfer to finish.",
                parent=self.sync_dialog or self.root,
            )
            return
        folder_text = self.folder.get().strip()
        address = self.address.get().strip()
        if not folder_text or not address:
            self.show_sync_error(
                "The Omblepy folder or Bluetooth address is missing. Add them in Device Setup, then try again.",
                ValueError("The Omblepy folder and Bluetooth address are required."), "configuration",
            )
            return
        try:
            model = self.model_labels.get(self.model_label.get())
            if model is None:
                raise ValueError("Select an Omblepy-supported monitor model.")
            name = self.device_name.get() if (
                self.selected_device_address and self.selected_device_address.casefold() == address.casefold()
            ) else ""
            selection = validate_device_selection(DeviceSelection(model, address, name))
        except ValueError as exc:
            self.show_sync_error(
                "Check the monitor model and Bluetooth address in Device Setup, then try again.",
                exc, "configuration",
            )
            return
        try:
            folder = Path(folder_text).expanduser().resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            self.show_sync_error(
                "The Omblepy folder could not be opened. Check the folder in Device Setup, then try again.",
                exc, "configuration",
            )
            return
        self.download_stage = "reading"
        self.pending_device = selection if save_device else None
        transfer_folder = self.data_folder / uuid.uuid4().hex
        self.set_download_busy(True)
        if self.sync_dialog is not None:
            self.sync_dialog.begin()
        self.status.set("Reading from the monitor... This may take a minute.")

        def worker():
            try:
                result = transfer_readings(
                    folder, transfer_folder, address, self.database,
                    on_progress=lambda stage: self.results.put((TRANSFER_PROGRESS, stage)),
                    model=selection.model,
                )
                self.results.put((result, None))
            except (
                OSError, UnicodeError, csv.Error, ValueError, TypeError, OverflowError,
                RuntimeError, sqlite3.Error, subprocess.TimeoutExpired,
            ) as exc:
                self.results.put((None, exc.with_traceback(None)))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self.check_download)

    def check_download(self):
        while True:
            try:
                result, error = self.results.get_nowait()
            except queue.Empty:
                self.root.after(100, self.check_download)
                return
            if result is not TRANSFER_PROGRESS:
                break
            self.download_stage = error
            if self.sync_dialog is not None:
                self.sync_dialog.show_stage(error)
        if error is not None:
            self.pending_device = None
            self.set_download_busy(False)
            self.status.set("Transfer or archive failed; displayed readings may be out of date.")
            if self.sync_dialog is not None:
                self.sync_dialog.finish("Synchronisation failed. Please check the error and try again.", False)
            self.show_sync_error(describe_transfer_error(error, self.download_stage), error, self.download_stage)
            return
        rows, added, duplicates, conflicts = result
        details = []
        device_save_error = None
        if self.pending_device is not None:
            try:
                save_device_selection(self.device_selection_path, self.pending_device)
            except (OSError, UnicodeError, ValueError) as exc:
                device_save_error = exc
                self.device_status.set("Readings were saved, but the monitor selection could not be saved.")
                details.append("The monitor selection could not be saved.")
            else:
                self.device_status.set("Transfer complete. Monitor model and address saved for future use.")
            self.pending_device = None
        history_error = None
        if self.note_is_dirty():
            self.transfer_refresh_deferred = True
            self.status.set(
                f"Transfer saved. Added: {added}; already stored: {duplicates}; "
                f"conflicting timestamps skipped: {conflicts}. History will refresh after you save or cancel the note."
            )
            details.append("History will refresh after you save or cancel the note.")
        else:
            try:
                shown = self.show_rows(rows)
            except ValueError as exc:
                self.status.set("Readings were saved but could not be displayed.")
                details.append("Readings were saved, but history could not be refreshed.")
                history_error = exc
            else:
                self.status.set(
                    f"Showing {shown} of {len(rows)} saved readings. Added: {added}; already stored: {duplicates}; "
                    f"conflicting timestamps skipped: {conflicts}."
                )
        if self.tabs.select() == str(self.dashboard):
            if not self.dashboard.show_range(self.dashboard.active_period, self.dashboard.active_custom_range):
                details.append("The dashboard chart could not be refreshed.")
        elif self.tabs.select() == str(self.statistics):
            if not self.statistics.refresh():
                details.append("Measurement statistics could not be refreshed.")
        if conflicts:
            details.append(f"{conflicts} conflicting timestamp(s) were skipped; stored readings were not changed.")
        assignment_error = None
        if added:
            try:
                unassigned = count_unassigned_device_readings(self.database)
            except (OSError, sqlite3.Error) as exc:
                assignment_error = exc
                details.append("Could not check unassigned device readings.")
            else:
                if unassigned:
                    details.append(
                        f"{unassigned} device reading(s) remain unassigned in total; review Measurement Sessions."
                    )
                else:
                    details.append("Review automatic labels in Measurement Sessions.")
        flagged = sum(bool(measurement_warnings(*row[1:4])) for row in rows)
        value_warning = (
            f"{flagged} saved measurement(s) have zero, negative, non-integer or inconsistent values. "
            "Check the original values in Measurement History. This is not a diagnosis."
            if flagged else ""
        )
        if value_warning:
            details.append(value_warning)
        self.set_download_busy(False)
        if self.sync_dialog is not None:
            self.sync_dialog.finish(
                f"Synchronisation complete! Added: {added}; already stored: {duplicates}."
                + (" " + " ".join(details) if details else ""),
                True,
            )
        if device_save_error is not None:
            messagebox.showerror(
                "Could not save device",
                f"The readings were saved, but the monitor selection was not saved: {device_save_error}",
                parent=self.sync_dialog or self.root,
            )
        if assignment_error is not None:
            messagebox.showerror(
                "Could not check session assignments",
                f"The readings were saved, but unassigned device readings could not be checked: {assignment_error}",
                parent=self.sync_dialog or self.root,
            )
        if history_error is not None:
            self.show_sync_error(
                "The readings were saved, but Measurement History could not be refreshed. "
                "Try reopening Measurement History."
                + (f" {conflicts} conflicting timestamp(s) were skipped." if conflicts else "")
                + (f" {value_warning}" if value_warning else ""),
                history_error, "display",
            )
        elif conflicts or value_warning:
            messagebox.showwarning(
                "Check readings" if value_warning else "Conflicting readings",
                (f"{conflicts} readings had timestamps already stored with different values. "
                 "The stored readings were not changed." if conflicts else "")
                + ("\n\n" if conflicts and value_warning else "") + value_warning,
                parent=self.sync_dialog or self.root,
            )

    def close(self):
        if self.busy:
            messagebox.showinfo(
                "Device operation in progress",
                "Please wait for the Bluetooth search or transfer to finish before closing.",
            )
            return
        if not self.confirm_note_changes():
            return
        if not self.settings.confirm_changes():
            return
        dialog = getattr(self, "report_dialog", None)
        if dialog is not None and dialog.winfo_exists() and not dialog.close():
            return
        if self.manual_entry_dialog is not None and self.manual_entry_dialog.winfo_exists():
            if not self.manual_entry_dialog.close():
                return
        if self.csv_import_dialog is not None and self.csv_import_dialog.winfo_exists():
            self.csv_import_dialog.close()
        if self.monitoring_protocol_dialog is not None and self.monitoring_protocol_dialog.winfo_exists():
            if not self.monitoring_protocol_dialog.close():
                return
        self.root.destroy()
