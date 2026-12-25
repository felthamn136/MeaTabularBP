"""Validation and atomic persistence of manually entered measurements."""

import re
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, time

from .schema import connect_database, initialize_database


MAX_SQLITE_INTEGER = 9223372036854775807


class ManualEntryConflictError(ValueError):
    """A measurement already exists at the requested time."""


@dataclass(frozen=True)
class ManualMeasurement:
    timestamp: datetime
    systolic: int
    diastolic: int
    pulse: int


def parse_manual_measurement(values, parse_date):
    if len(values) != 5:
        raise ValueError("Complete all five measurement fields.")
    date_text, time_text, *numbers = (value.strip() for value in values)
    try:
        day = parse_date(date_text)
    except ValueError as exc:
        raise ValueError("Enter a valid measurement date in DD/MM/YYYY format.") from exc
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?", time_text):
        raise ValueError("Enter the measurement time as HH:MM or HH:MM:SS (24-hour).")
    if any(not re.fullmatch(r"[0-9]{1,19}", value) for value in numbers):
        raise ValueError("Enter systolic, diastolic and pulse as positive whole numbers.")
    measurement = ManualMeasurement(datetime.combine(day, time.fromisoformat(time_text)), *(int(value) for value in numbers))
    validate_manual_measurement(measurement)
    return measurement


def validate_manual_measurement(measurement):
    if not isinstance(measurement.timestamp, datetime) or measurement.timestamp.tzinfo is not None or measurement.timestamp.microsecond:
        raise ValueError("Enter a valid local measurement date and time.")
    if any(type(value) is not int or not 1 <= value <= MAX_SQLITE_INTEGER for value in (
        measurement.systolic, measurement.diastolic, measurement.pulse,
    )):
        raise ValueError("Enter systolic, diastolic and pulse as positive whole numbers that fit in the database.")


def database_timestamp(value):
    return (
        f"{value.year:04d}-{value.month:02d}-{value.day:02d} "
        f"{value.hour:02d}:{value.minute:02d}:{value.second:02d}"
    )


def save_manual_measurements(database, measurements):
    measurements = tuple(measurements)
    if not measurements:
        raise ValueError("Add at least one measurement before saving.")
    for measurement in measurements:
        validate_manual_measurement(measurement)
    timestamps = tuple(database_timestamp(item.timestamp) for item in measurements)
    if len(set(timestamps)) != len(timestamps):
        raise ManualEntryConflictError("Each entry must have a different date and time. No entries were saved.")
    initialize_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            for timestamp, measurement in zip(timestamps, measurements):
                if connection.execute("SELECT 1 FROM readings WHERE datetime = ?", (timestamp,)).fetchone():
                    raise ManualEntryConflictError(
                        f"A measurement already exists at {measurement.timestamp:%d/%m/%Y %H:%M:%S}. "
                        "Change its time or remove it from this batch. No entries were saved."
                    )
                cursor = connection.execute(
                    "INSERT INTO readings (datetime, sys, dia, bpm, mov, ihb) VALUES (?, ?, ?, ?, -1, -1)",
                    (timestamp, measurement.systolic, measurement.diastolic, measurement.pulse),
                )
                connection.execute("INSERT INTO manual_readings (reading_id) VALUES (?)", (cursor.lastrowid,))
