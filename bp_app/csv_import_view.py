"""CSV column mapping and measurement import dialog."""

import csv
import re
import sqlite3
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .csv_import import DATE_FORMATS, parse_import_rows, preview_import, read_import_file, save_import
from .readings import measurement_warnings


FIELD_LABELS = (
    ("date", "Date or date/time *"),
    ("time", "Time (if separate)"),
    ("systolic", "Systolic *"),
    ("diastolic", "Diastolic *"),
    ("pulse", "Pulse *"),
    ("movement", "Movement flag"),
    ("heartbeat", "Heartbeat flag"),
    ("note", "Measurement note"),
)
ALIASES = {
    "date": ("datetime", "measurementdatetime", "date", "measurementdate", "timestamp"),
    "time": ("time", "measurementtime"),
    "systolic": ("sys", "systolic", "systolicreading", "systolicmmhg"),
    "diastolic": ("dia", "diastolic", "diastolicreading", "diastolicmmhg"),
    "pulse": ("bpm", "pulse", "pulsebpm", "heartrate", "heartratebpm"),
    "movement": ("mov", "movement", "movementflag"),
    "heartbeat": ("ihb", "heartbeat", "heartbeatflag", "irregularheartbeat"),
    "note": ("note", "notes", "measurementnote", "measurementnotes"),
}


class CSVImportDialog(tk.Toplevel):
    def __init__(self, parent, database, center_window, saved):
        super().__init__(parent)
        self.withdraw()
        self.transient(parent)
        self.title("Import CSV")
        self.database = database
        self.saved = saved
        self.source = None
        self.rows = ()
        self.warning_lines = ()
        self.mapping = {field: tk.StringVar(master=self) for field, _ in FIELD_LABELS}
        self.date_format = tk.StringVar(master=self)
        self.file_name = tk.StringVar(master=self, value="No file selected")
        self.status = tk.StringVar(master=self, value="Choose a CSV file and map its columns.")

        content = ttk.Frame(self, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Import measurements from CSV", font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        ttk.Label(
            content,
            text="Choose a comma-separated UTF-8 CSV with a header row. Map the columns and select the "
                 "date format, then preview before importing. Only mapped columns are imported.",
            wraplength=840, justify="left",
        ).pack(anchor="w", pady=(8, 8))
        file_row = ttk.Frame(content)
        file_row.pack(fill="x")
        self.choose_button = ttk.Button(file_row, text="Choose CSV", command=self.choose_file)
        self.choose_button.pack(side="left", padx=(0, 8))
        ttk.Label(file_row, textvariable=self.file_name).pack(side="left", fill="x", expand=True)

        fields = ttk.LabelFrame(content, text="Column mapping", padding=8)
        fields.pack(fill="x", pady=(10, 0))
        self.column_boxes = {}
        for index, (field, label) in enumerate(FIELD_LABELS):
            row, column = divmod(index, 4)
            ttk.Label(fields, text=label).grid(row=row * 2, column=column, sticky="w", padx=(0, 8))
            box = ttk.Combobox(fields, textvariable=self.mapping[field], state="readonly", width=22)
            box.grid(row=row * 2 + 1, column=column, sticky="ew", padx=(0, 8), pady=(2, 8))
            fields.columnconfigure(column, weight=1)
            self.column_boxes[field] = box
            self.mapping[field].trace_add("write", self.invalidate_preview)
        ttk.Label(fields, text="Date format *").grid(row=4, column=0, sticky="w")
        self.date_box = ttk.Combobox(
            fields, textvariable=self.date_format, values=tuple(DATE_FORMATS), state="readonly", width=22,
        )
        self.date_box.grid(row=5, column=0, sticky="ew", padx=(0, 8), pady=(2, 0))
        self.date_format.trace_add("write", self.invalidate_preview)
        ttk.Label(
            fields, text="Times: HH:MM or HH:MM:SS (24-hour), or AM/PM. "
                         "Flags: 0, 1 or blank (not recorded).",
            wraplength=620,
        ).grid(row=5, column=1, columnspan=3, sticky="w")

        table_frame = ttk.Frame(content)
        table_frame.pack(fill="both", expand=True, pady=(10, 0))
        columns = ("line", "status", "date", "systolic", "diastolic", "pulse", "movement", "heartbeat", "note")
        self.preview_table = ttk.Treeview(table_frame, columns=columns, show="headings", height=8)
        for column, heading, width in (
            ("line", "CSV line", 65), ("status", "Status", 85), ("date", "Date and time", 145),
            ("systolic", "Systolic", 75), ("diastolic", "Diastolic", 75), ("pulse", "Pulse", 65),
            ("movement", "Movement", 95), ("heartbeat", "Heartbeat", 95), ("note", "Note", 170),
        ):
            self.preview_table.heading(column, text=heading)
            self.preview_table.column(column, width=width, minwidth=55, stretch=column == "note")
        vertical = ttk.Scrollbar(table_frame, orient="vertical", command=self.preview_table.yview)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self.preview_table.xview)
        self.preview_table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.preview_table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        ttk.Label(content, textvariable=self.status, wraplength=840).pack(anchor="w", pady=(8, 0))

        actions = ttk.Frame(content)
        actions.pack(fill="x", pady=(12, 0))
        self.preview_button = ttk.Button(actions, text="Preview", command=self.preview)
        self.preview_button.pack(side="left", padx=(0, 8))
        self.import_button = ttk.Button(actions, text="Import measurements", command=self.import_rows, state="disabled")
        self.import_button.pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Close", command=self.close).pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self.close)
        center_window(self, parent)
        self.grab_set()

    def invalidate_preview(self, *_args):
        self.rows = ()
        self.warning_lines = ()
        if hasattr(self, "import_button"):
            self.import_button.configure(state="disabled")
            self.preview_table.delete(*self.preview_table.get_children())
            self.status.set("Mapping changed. Preview the file again before importing.")

    def choose_file(self):
        name = filedialog.askopenfilename(
            parent=self, title="Choose a CSV file",
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if not name:
            return
        try:
            source = read_import_file(Path(name))
        except (OSError, UnicodeError, csv.Error, ValueError) as exc:
            messagebox.showerror("Could not read CSV", str(exc), parent=self)
            return
        self.source = source
        self.invalidate_preview()
        self.file_name.set(Path(name).name)
        normalized = {re.sub(r"[^a-z0-9]", "", header.casefold()): header for header in source.headers}
        for field, _ in FIELD_LABELS:
            self.column_boxes[field].configure(values=("", *source.headers))
            self.mapping[field].set(next((normalized[name] for name in ALIASES[field] if name in normalized), ""))
        self.date_format.set("")
        self.status.set(f"Loaded {len(source.rows)} row(s). Check the mapping and select a date format.")

    def preview(self):
        if self.source is None:
            messagebox.showerror("No CSV selected", "Choose a CSV file first.", parent=self)
            return
        try:
            rows = parse_import_rows(self.source, {name: variable.get() for name, variable in self.mapping.items()},
                                     self.date_format.get())
            result = preview_import(self.database, rows)
        except (OSError, sqlite3.Error, ValueError, OverflowError) as exc:
            self.invalidate_preview()
            messagebox.showerror("Could not preview CSV", str(exc), parent=self)
            return
        self.preview_table.delete(*self.preview_table.get_children())
        for item in result:
            reading = item.row.reading
            measurement = reading.measurement
            self.preview_table.insert("", "end", values=(
                item.row.line, item.status, measurement.timestamp.strftime("%d/%m/%Y %H:%M:%S"),
                measurement.systolic, measurement.diastolic, measurement.pulse,
                "Not recorded" if reading.movement is None else reading.movement,
                "Not recorded" if reading.heartbeat is None else reading.heartbeat, reading.note,
            ))
        self.rows = rows
        self.warning_lines = tuple(
            item.row.line for item in result
            if measurement_warnings(
                item.row.reading.measurement.systolic, item.row.reading.measurement.diastolic,
                item.row.reading.measurement.pulse,
            )
        )
        counts = {status: sum(item.status == status for item in result) for status in ("New", "Duplicate", "Conflict")}
        self.status.set(
            f"{counts['New']} new, {counts['Duplicate']} duplicate(s), {counts['Conflict']} conflict(s). "
            "Duplicates and conflicts will be skipped; existing readings are never changed."
            + (f" Check systolic and diastolic on CSV line(s): {', '.join(map(str, self.warning_lines))}."
               if self.warning_lines else "")
        )
        self.import_button.configure(state="normal" if counts["New"] else "disabled")

    def import_rows(self):
        if not self.rows:
            messagebox.showerror("Preview required", "Preview the current mapping before importing.", parent=self)
            return
        if not messagebox.askyesno(
            "Import measurements", "Import new measurements from this preview? "
            "Duplicates and conflicts will be skipped."
            + ("\n\nSystolic is not greater than diastolic on CSV line(s): "
               + ", ".join(map(str, self.warning_lines))
               + ". Check the original values. This is not a diagnosis."
               if self.warning_lines else ""),
            parent=self, default="no",
        ):
            return
        try:
            result = save_import(self.database, self.rows)
        except (OSError, sqlite3.Error, ValueError, OverflowError) as exc:
            messagebox.showerror("Could not import measurements", str(exc), parent=self)
            return
        counts = {status: sum(item.status == status for item in result) for status in ("New", "Duplicate", "Conflict")}
        messagebox.showinfo(
            "CSV import complete",
            f"Imported {counts['New']} measurement(s). Skipped {counts['Duplicate']} duplicate(s) "
            f"and {counts['Conflict']} conflict(s).", parent=self,
        )
        self.grab_release()
        self.destroy()
        self.saved(counts["New"])

    def close(self):
        self.grab_release()
        self.destroy()
        return True
