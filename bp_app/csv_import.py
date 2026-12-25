"""Read, validate, preview and atomically import mapped CSV measurements."""

import csv
import re
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .manual_entry import ManualMeasurement, database_timestamp, validate_manual_measurement
from .schema import connect_database, database_available, initialize_database


DATE_FORMATS = {
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
    "YYYY-MM-DD": "%Y-%m-%d",
}
REQUIRED_FIELDS = ("date", "systolic", "diastolic", "pulse")
OPTIONAL_FIELDS = ("time", "movement", "heartbeat", "note")


@dataclass(frozen=True)
class ImportFile:
    headers: tuple
    rows: tuple


@dataclass(frozen=True)
class ImportReading:
    measurement: ManualMeasurement
    movement: Optional[int]
    heartbeat: Optional[int]
    note: str


@dataclass(frozen=True)
class ImportRow:
    line: int
    reading: ImportReading


@dataclass(frozen=True)
class PreviewRow:
    row: ImportRow
    status: str


def read_import_file(path):
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file, strict=True)
        try:
            headers = tuple(header.strip() for header in next(reader))
        except StopIteration as exc:
            raise ValueError("The CSV file is empty.") from exc
        if not headers or any(not header for header in headers):
            raise ValueError("Every CSV column must have a header.")
        if len({header.casefold() for header in headers}) != len(headers):
            raise ValueError("CSV column headers must be unique.")
        rows = []
        for values in reader:
            line = reader.line_num
            if not any(value.strip() for value in values):
                continue
            if len(values) != len(headers):
                raise ValueError(f"CSV line {line}: expected {len(headers)} columns, found {len(values)}.")
            rows.append((line, tuple(values)))
    if not rows:
        raise ValueError("The CSV file has no measurement rows.")
    return ImportFile(headers, tuple(rows))


def parse_import_rows(source, mapping, date_format):
    if date_format not in DATE_FORMATS:
        raise ValueError("Choose the date format used in the CSV file.")
    for field in REQUIRED_FIELDS:
        if not mapping.get(field):
            raise ValueError(f"Select the {field} column.")
    selected = [mapping.get(field, "") for field in (*REQUIRED_FIELDS, *OPTIONAL_FIELDS)]
    selected = [column for column in selected if column]
    if len(set(selected)) != len(selected) or any(column not in source.headers for column in selected):
        raise ValueError("Select a different valid CSV column for each field.")
    indexes = {field: source.headers.index(column) for field, column in mapping.items() if column}

    def value(values, field):
        return values[indexes[field]].strip() if field in indexes else ""

    rows = []
    for line, values in source.rows:
        try:
            date_text = value(values, "date")
            time_text = value(values, "time")
            if not time_text:
                parts = re.split(r"[ T]", date_text, maxsplit=1)
                if len(parts) != 2:
                    raise ValueError("Include a measurement time or map a separate time column.")
                date_text, time_text = parts
            timestamp = None
            for time_format in ("%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p"):
                try:
                    timestamp = datetime.strptime(
                        f"{date_text} {time_text}", f"{DATE_FORMATS[date_format]} {time_format}",
                    )
                    break
                except ValueError:
                    continue
            if timestamp is None:
                raise ValueError("The date or time does not match the selected date format.")
            numbers = [value(values, field) for field in ("systolic", "diastolic", "pulse")]
            if any(not re.fullmatch(r"[0-9]{1,19}", number) for number in numbers):
                raise ValueError("Systolic, diastolic and pulse must be positive whole numbers.")
            measurement = ManualMeasurement(timestamp, *(int(number) for number in numbers))
            validate_manual_measurement(measurement)
            flags = []
            for field in ("movement", "heartbeat"):
                flag = value(values, field)
                if flag not in ("", "0", "1"):
                    raise ValueError(f"{field.capitalize()} must be 0, 1 or blank.")
                flags.append(int(flag) if flag else None)
            note = values[indexes["note"]] if "note" in indexes else ""
            rows.append(ImportRow(line, ImportReading(measurement, *flags, note if note.strip() else "")))
        except ValueError as exc:
            raise ValueError(f"CSV line {line}: {exc}") from exc
    return tuple(rows)


def _existing_readings(connection):
    existing = {}
    rows = connection.execute(
        """SELECT r.datetime, r.sys, r.dia, r.bpm,
                  CASE WHEN m.reading_id IS NOT NULL OR i.movement_recorded = 0 THEN NULL ELSE r.mov END,
                  CASE WHEN m.reading_id IS NOT NULL OR i.heartbeat_recorded = 0 THEN NULL ELSE r.ihb END,
                  COALESCE(n.note_text, '')
           FROM readings r
           LEFT JOIN manual_readings m ON m.reading_id = r.reading_id
           LEFT JOIN imported_readings i ON i.reading_id = r.reading_id
           LEFT JOIN measurement_notes n ON n.reading_id = r.reading_id"""
    )
    for timestamp, systolic, diastolic, pulse, movement, heartbeat, note in rows:
        existing[timestamp] = (systolic, diastolic, pulse, movement, heartbeat, note)
    return existing


def _classify(rows, existing):
    result = []
    for row in rows:
        reading = row.reading
        measurement = reading.measurement
        timestamp = database_timestamp(measurement.timestamp)
        values = (measurement.systolic, measurement.diastolic, measurement.pulse,
                  reading.movement, reading.heartbeat, reading.note)
        previous = existing.get(timestamp)
        if previous is None:
            status = "New"
            existing[timestamp] = values
        elif (previous[:3] == values[:3]
              and all(value is None or value == old for old, value in zip(previous[3:5], values[3:5]))
              and (not reading.note or reading.note == previous[5])):
            status = "Duplicate"
        else:
            status = "Conflict"
        result.append(PreviewRow(row, status))
    return tuple(result)


def preview_import(database, rows):
    if not rows:
        raise ValueError("The CSV file has no measurements to import.")
    if not database_available(database):
        return _classify(rows, {})
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        return _classify(rows, _existing_readings(connection))


def save_import(database, rows):
    if not rows:
        raise ValueError("The CSV file has no measurements to import.")
    for row in rows:
        validate_manual_measurement(row.reading.measurement)
        if row.reading.movement not in (None, 0, 1) or row.reading.heartbeat not in (None, 0, 1):
            raise ValueError("Import flags must be 0, 1 or not recorded.")
    initialize_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            preview = _classify(rows, _existing_readings(connection))
            for item in preview:
                if item.status != "New":
                    continue
                reading = item.row.reading
                measurement = reading.measurement
                cursor = connection.execute(
                    "INSERT INTO readings (datetime, sys, dia, bpm, mov, ihb) VALUES (?, ?, ?, ?, ?, ?)",
                    (database_timestamp(measurement.timestamp), measurement.systolic, measurement.diastolic,
                     measurement.pulse, reading.movement if reading.movement is not None else 0,
                     reading.heartbeat if reading.heartbeat is not None else 0),
                )
                connection.execute(
                    "INSERT INTO imported_readings (reading_id, movement_recorded, heartbeat_recorded) VALUES (?, ?, ?)",
                    (cursor.lastrowid, int(reading.movement is not None), int(reading.heartbeat is not None)),
                )
                if reading.note:
                    connection.execute(
                        "INSERT INTO measurement_notes (reading_id, note_text, revision) VALUES (?, ?, ?)",
                        (cursor.lastrowid, reading.note, uuid.uuid4().hex),
                    )
    return preview
