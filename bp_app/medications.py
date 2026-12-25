"""Patient-entered medications and explicitly reported medication events."""

import re
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from typing import Optional

from .schema import connect_database, database_available, initialize_database


REPORTED_STATUSES = {"Taken": "taken", "Not taken": "not_taken", "Unsure": "unsure"}


class MedicationConflictError(RuntimeError):
    """A medication or event changed since it was loaded."""


@dataclass(frozen=True)
class Medication:
    medication_id: int
    name: str
    strength: str
    schedule: str
    start_date: str
    end_date: str
    status: str
    revision: str


@dataclass(frozen=True)
class MedicationInput:
    name: str
    strength: str
    schedule: str
    start_date: str
    end_date: str
    status: str


@dataclass(frozen=True)
class MedicationEvent:
    event_id: int
    medication_id: int
    event_date: str
    reported_status: str
    actual_time: str
    notes: str
    revision: str


@dataclass(frozen=True)
class EventInput:
    event_date: str
    reported_status: str
    actual_time: str
    notes: str


def validate_text(value, label, multiline=False):
    if not isinstance(value, str) or value != value.strip():
        raise ValueError(f"{label} must be text without surrounding whitespace.")
    if any((ord(char) < 32 and not (multiline and char in "\n\t")) or ord(char) == 127 for char in value):
        raise ValueError(f"{label} contains an unsupported control character.")


def validate_date(value, label, required=False):
    if not value and not required:
        return
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a valid date.") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{label} must be a valid date.")


def validate_medication(data: MedicationInput):
    for label, value in (("Medication", data.name), ("Strength", data.strength), ("Schedule", data.schedule)):
        validate_text(value, label)
    if not data.name:
        raise ValueError("Enter a medication name.")
    validate_date(data.start_date, "Start date")
    validate_date(data.end_date, "End date")
    if data.start_date and data.end_date and data.start_date > data.end_date:
        raise ValueError("End date must be on or after start date.")
    if data.status not in ("active", "archived"):
        raise ValueError("Choose a valid medication status.")


def validate_event(data: EventInput):
    validate_date(data.event_date, "Event date", required=True)
    if data.reported_status not in REPORTED_STATUSES.values():
        raise ValueError("Choose the patient-reported status.")
    if data.actual_time and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", data.actual_time):
        raise ValueError("Actual time must use HH:MM (24-hour) format.")
    validate_text(data.notes, "Notes", multiline=True)


def load_medication_workspace(database):
    if not database_available(database):
        return (), ()
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        connection.execute("BEGIN")
        medications = tuple(Medication(*row) for row in connection.execute(
            """SELECT medication_id, name, strength, schedule, start_date, end_date, status, revision
               FROM medications ORDER BY status, name COLLATE NOCASE, medication_id"""
        ))
        events = tuple(MedicationEvent(*row) for row in connection.execute(
            """SELECT event_id, medication_id, event_date, reported_status, actual_time, notes, revision
               FROM medication_events ORDER BY event_date DESC, actual_time DESC, event_id DESC"""
        ))
    for medication in medications:
        validate_medication(MedicationInput(
            medication.name, medication.strength, medication.schedule,
            medication.start_date, medication.end_date, medication.status,
        ))
    ids = {medication.medication_id for medication in medications}
    for event in events:
        validate_event(EventInput(event.event_date, event.reported_status, event.actual_time, event.notes))
        if event.medication_id not in ids:
            raise sqlite3.IntegrityError("A medication event refers to a missing medication.")
    return medications, events


def save_medication(database, data: MedicationInput, previous: Optional[Medication] = None):
    validate_medication(data)
    if previous is not None and not database.is_file():
        raise FileNotFoundError("The medication database could not be found.")
    initialize_database(database)
    revision = uuid.uuid4().hex
    values = (data.name, data.strength, data.schedule, data.start_date, data.end_date, data.status, revision)
    with closing(connect_database(database)) as connection:
        with connection:
            if previous is None:
                cursor = connection.execute(
                    """INSERT INTO medications (name, strength, schedule, start_date, end_date, status, revision)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    values,
                )
                return cursor.lastrowid
            cursor = connection.execute(
                """UPDATE medications SET name = ?, strength = ?, schedule = ?, start_date = ?, end_date = ?,
                   status = ?, revision = ?, updated_utc = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                   WHERE medication_id = ? AND revision = ?""",
                (*values, previous.medication_id, previous.revision),
            )
            if cursor.rowcount != 1:
                raise MedicationConflictError("Medication changed in another window. Refresh and try again.")
    return previous.medication_id


def save_medication_event(
    database, medication: Medication, data: EventInput, previous: Optional[MedicationEvent] = None,
):
    validate_event(data)
    if not database.is_file():
        raise FileNotFoundError("The medication database could not be found.")
    initialize_database(database)
    revision = uuid.uuid4().hex
    values = (medication.medication_id, data.event_date, data.reported_status, data.actual_time, data.notes, revision)
    with closing(connect_database(database)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT revision FROM medications WHERE medication_id = ?", (medication.medication_id,)
            ).fetchone()
            if current is None or current[0] != medication.revision:
                raise MedicationConflictError("Medication changed in another window. Refresh and try again.")
            if previous is None:
                cursor = connection.execute(
                    """INSERT INTO medication_events
                       (medication_id, event_date, reported_status, actual_time, notes, revision)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    values,
                )
                return cursor.lastrowid
            cursor = connection.execute(
                """UPDATE medication_events SET medication_id = ?, event_date = ?, reported_status = ?,
                   actual_time = ?, notes = ?, revision = ?, updated_utc = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                   WHERE event_id = ? AND revision = ?""",
                (*values, previous.event_id, previous.revision),
            )
            if cursor.rowcount != 1:
                raise MedicationConflictError("Medication event changed in another window. Refresh and try again.")
    return previous.event_id
