"""Explicit session creation, assignment and summary queries."""

import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional

from .schema import connect_database, database_available, initialize_database
from .automatic_sessions import timing_guidance, tracking_bounds


class SessionConflictError(RuntimeError):
    """A session or assignment changed since it was loaded."""


class _IntegerSum:
    def __init__(self):
        self.total = 0

    def step(self, value):
        if value is not None:
            if type(value) is not int:
                raise ValueError("A saved measurement has an invalid numeric value.")
            self.total += value

    def finalize(self):
        return str(self.total)


def _register_integer_sum(connection):
    connection.create_aggregate("measurement_sum", 1, _IntegerSum)


@dataclass(frozen=True)
class SessionSnapshot:
    session_id: int
    session_date: str
    period: str
    created_utc: str
    status: str
    finished_utc: Optional[str]
    revision: str
    reading_count: int
    systolic_sum: int
    diastolic_sum: int
    bpm_sum: int
    timing: str = ""


@dataclass(frozen=True)
class SessionReading:
    reading_id: int
    timestamp: str
    systolic: int
    diastolic: int
    bpm: int
    session_id: Optional[int]
    session_date: Optional[str]
    session_period: Optional[str]
    session_status: Optional[str]
    session_revision: Optional[str]


def create_session(database, session_date, period):
    try:
        parsed_date = date.fromisoformat(session_date)
    except (TypeError, ValueError) as exc:
        raise ValueError("Session date must be a valid YYYY-MM-DD date.") from exc
    if parsed_date.isoformat() != session_date:
        raise ValueError("Session date must be a valid YYYY-MM-DD date.")
    if period not in ("morning", "evening"):
        raise ValueError("Session period must be morning or evening.")
    initialize_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            cursor = connection.execute(
                "INSERT INTO sessions (session_date, period, revision) VALUES (?, ?, ?)",
                (session_date, period, uuid.uuid4().hex),
            )
            return cursor.lastrowid


def assign_readings(database, session_id, timestamps):
    timestamps = tuple(timestamps)
    if not timestamps:
        raise ValueError("At least one reading must be selected.")
    if not database.is_file():
        raise FileNotFoundError(f"Readings database not found: {database}")
    initialize_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            for timestamp in timestamps:
                reading = connection.execute(
                    "SELECT reading_id FROM readings WHERE datetime = ?", (timestamp,)
                ).fetchone()
                if reading is None:
                    raise sqlite3.IntegrityError("The selected reading does not exist.")
                connection.execute(
                    "INSERT INTO session_readings (reading_id, session_id) VALUES (?, ?)",
                    (reading[0], session_id),
                )


def unassign_reading(database, session_id, timestamp):
    if not database.is_file():
        raise FileNotFoundError(f"Readings database not found: {database}")
    initialize_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            cursor = connection.execute(
                """DELETE FROM session_readings
                   WHERE reading_id = (SELECT reading_id FROM readings WHERE datetime = ?)
                   AND session_id = ?""",
                (timestamp, session_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("The reading is not assigned to that session.")


def list_session_summaries(database):
    if not database_available(database):
        return []
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        _register_integer_sum(connection)
        rows = connection.execute(
            """SELECT s.session_id, s.session_date, s.period,
                      COUNT(r.datetime), COALESCE(measurement_sum(r.sys), '0'),
                      COALESCE(measurement_sum(r.dia), '0'), COALESCE(measurement_sum(r.bpm), '0'),
                      CASE
                          WHEN COUNT(r.datetime) = 0 THEN 'empty'
                          WHEN COUNT(r.datetime) = 1 THEN 'single'
                          ELSE 'average'
                      END
               FROM sessions AS s
               LEFT JOIN session_readings AS sr ON sr.session_id = s.session_id
               LEFT JOIN readings AS r ON r.reading_id = sr.reading_id
               GROUP BY s.session_id, s.session_date, s.period
               ORDER BY s.session_date, s.session_id"""
        ).fetchall()
    return [(*row[:4], *(int(value) for value in row[4:7]), row[7]) for row in rows]


def list_session_readings(database, period):
    if period not in ("morning", "evening"):
        raise ValueError("Session period must be morning or evening.")
    if not database_available(database):
        return []
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        return connection.execute(
            """SELECT r.datetime, r.sys, r.dia, r.bpm, r.mov, r.ihb
               FROM readings AS r
               JOIN session_readings AS sr ON sr.reading_id = r.reading_id
               JOIN sessions AS s ON s.session_id = sr.session_id
               WHERE s.period = ?
               ORDER BY r.datetime""",
            (period,),
        ).fetchall()


def load_session_workspace(database):
    if not database_available(database):
        return (), ()
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        _register_integer_sum(connection)
        connection.execute("BEGIN")
        sessions = connection.execute(
            """SELECT s.session_id, s.session_date, s.period, s.created_utc, s.status, s.finished_utc, s.revision,
                      COUNT(r.reading_id), COALESCE(measurement_sum(r.sys), '0'),
                      COALESCE(measurement_sum(r.dia), '0'), COALESCE(measurement_sum(r.bpm), '0')
               FROM sessions AS s
               LEFT JOIN session_readings AS sr ON sr.session_id = s.session_id
               LEFT JOIN readings AS r ON r.reading_id = sr.reading_id
               GROUP BY s.session_id
               ORDER BY s.session_date DESC, s.session_id DESC"""
        ).fetchall()
        readings = connection.execute(
            """SELECT r.reading_id, r.datetime, r.sys, r.dia, r.bpm,
                      s.session_id, s.session_date, s.period, s.status, s.revision
               FROM readings AS r
               LEFT JOIN session_readings AS sr ON sr.reading_id = r.reading_id
               LEFT JOIN sessions AS s ON s.session_id = sr.session_id
               ORDER BY r.datetime DESC"""
        ).fetchall()
        timing_rows = connection.execute(
            """SELECT s.session_id, s.session_date, s.period, a.wake_time, a.bed_time, MIN(r.datetime)
               FROM sessions s LEFT JOIN automatic_sessions a ON a.session_id = s.session_id
               LEFT JOIN session_readings sr ON sr.session_id = s.session_id
               LEFT JOIN readings r ON r.reading_id = sr.reading_id
               GROUP BY s.session_id"""
        ).fetchall()
    morning_starts = {}
    for _, day, period, wake, bed, first in timing_rows:
        if period == "morning" and first is not None:
            start = datetime.strptime(first, "%Y-%m-%d %H:%M:%S")
            belongs = tracking_bounds(start, wake, bed)[0].date().isoformat() == day if wake else start.date().isoformat() == day
            if belongs:
                morning_starts.setdefault(day, []).append(start)
    guidance = {}
    for session_id, day, period, wake, bed, first in timing_rows:
        if wake is None or first is None:
            continue
        start = datetime.strptime(first, "%Y-%m-%d %H:%M:%S")
        if tracking_bounds(start, wake, bed)[0].date().isoformat() != day:
            guidance[session_id] = "Review session dates"
            continue
        previous = [value for value in morning_starts.get(day, ()) if value <= start]
        guidance[session_id] = timing_guidance(start, period, wake, bed, max(previous) if previous else None)
    return (
        tuple(SessionSnapshot(*row[:8], *(int(value) for value in row[8:11]), guidance.get(row[0], "")) for row in sessions),
        tuple(SessionReading(*row) for row in readings),
    )


def change_session_status(database, snapshot: SessionSnapshot, status):
    if (snapshot.status, status) not in (("in_progress", "completed"), ("completed", "in_progress")):
        raise ValueError("Only an in-progress session can be finished, or a completed session resumed.")
    if not database.is_file():
        raise FileNotFoundError(f"Readings database not found: {database}")
    initialize_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            cursor = connection.execute(
                """UPDATE sessions SET status = ?,
                       finished_utc = CASE WHEN ? = 'completed' THEN strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                                           ELSE NULL END,
                       revision = ?
                   WHERE session_id = ? AND status = ? AND revision = ?""",
                (status, status, uuid.uuid4().hex, snapshot.session_id, snapshot.status, snapshot.revision),
            )
            if cursor.rowcount != 1:
                raise SessionConflictError("The session changed in another window. Refresh sessions and try again.")


def delete_session(database, snapshot: SessionSnapshot):
    if not database.is_file():
        raise FileNotFoundError(f"Readings database not found: {database}")
    initialize_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT status, revision FROM sessions WHERE session_id = ?", (snapshot.session_id,)
            ).fetchone()
            if current != (snapshot.status, snapshot.revision):
                raise SessionConflictError("The session changed in another window. Refresh sessions and try again.")
            if snapshot.status == "completed":
                # The assignment guard requires an in-progress session; all changes roll back together.
                connection.execute(
                    "UPDATE sessions SET status = 'in_progress', finished_utc = NULL, revision = ? WHERE session_id = ?",
                    (uuid.uuid4().hex, snapshot.session_id),
                )
            connection.execute("DELETE FROM session_readings WHERE session_id = ?", (snapshot.session_id,))
            connection.execute("DELETE FROM sessions WHERE session_id = ?", (snapshot.session_id,))


def update_session_assignments(database, readings, target: Optional[SessionSnapshot]):
    readings = tuple(readings)
    if not readings:
        raise ValueError("Select at least one measurement.")
    if len({reading.reading_id for reading in readings}) != len(readings):
        raise ValueError("A measurement cannot be selected more than once.")
    if not database.is_file():
        raise FileNotFoundError(f"Readings database not found: {database}")
    if target is not None and target.status != "in_progress":
        raise ValueError("Resume the completed session before changing its measurements.")
    initialize_database(database)
    changed = 0
    with closing(connect_database(database)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            if target is not None:
                current = connection.execute(
                    "SELECT status, revision FROM sessions WHERE session_id = ?", (target.session_id,)
                ).fetchone()
                if current != (target.status, target.revision):
                    raise SessionConflictError("The selected session changed. Refresh sessions and try again.")
            changes = []
            for reading in readings:
                current = connection.execute(
                    """SELECT sr.session_id, s.status, s.revision FROM readings AS r
                       LEFT JOIN session_readings AS sr ON sr.reading_id = r.reading_id
                       LEFT JOIN sessions AS s ON s.session_id = sr.session_id
                       WHERE r.reading_id = ?""",
                    (reading.reading_id,),
                ).fetchone()
                if current is None or (current[0], current[2]) != (reading.session_id, reading.session_revision):
                    raise SessionConflictError("An assignment changed. Refresh measurements and try again.")
                if target is None and current[0] is None:
                    raise ValueError("Select only assigned measurements to unassign.")
                if target is not None and current[0] == target.session_id:
                    continue
                if current[1] == "completed":
                    raise ValueError("Resume completed sessions before changing their measurements.")
                changes.append((reading, current))
            for reading, current in changes:
                if target is None:
                    connection.execute("DELETE FROM session_readings WHERE reading_id = ?", (reading.reading_id,))
                elif current[0] is None:
                    connection.execute(
                        "INSERT INTO session_readings (reading_id, session_id) VALUES (?, ?)",
                        (reading.reading_id, target.session_id),
                    )
                else:
                    connection.execute(
                        "UPDATE session_readings SET session_id = ? WHERE reading_id = ?",
                        (target.session_id, reading.reading_id),
                    )
                changed += 1
    return changed
