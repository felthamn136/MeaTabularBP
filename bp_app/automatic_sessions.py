"""Opt-in Bluetooth session grouping and non-diagnostic timing guidance."""

import re
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Optional

from .schema import connect_database, database_available, initialize_database


@dataclass(frozen=True)
class AutomaticSessionSettings:
    enabled: bool
    wake_time: str
    bed_time: str
    revision: Optional[str] = None


def validate_settings(settings):
    if type(settings.enabled) is not bool:
        raise ValueError("Choose whether automatic sessions are enabled.")
    for value in (settings.wake_time, settings.bed_time):
        if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
            raise ValueError("Enter wake and bed times as HH:MM (24-hour).")
    if settings.wake_time == settings.bed_time:
        raise ValueError("Wake and bed times must be different.")


def load_settings(database):
    if not database_available(database):
        return None
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        row = connection.execute(
            "SELECT enabled, wake_time, bed_time, revision FROM automatic_session_settings WHERE id = 1"
        ).fetchone()
    if row is None:
        return None
    if row[0] not in (0, 1):
        raise ValueError("The saved automatic session setting is invalid.")
    settings = AutomaticSessionSettings(bool(row[0]), *row[1:])
    validate_settings(settings)
    return settings


def save_settings(database, previous, settings):
    validate_settings(settings)
    initialize_database(database)
    revision = uuid.uuid4().hex
    with closing(connect_database(database)) as connection:
        with connection:
            if previous is None:
                cursor = connection.execute(
                    """INSERT INTO automatic_session_settings (id, enabled, wake_time, bed_time, revision)
                       SELECT 1, ?, ?, ?, ? WHERE NOT EXISTS
                       (SELECT 1 FROM automatic_session_settings WHERE id = 1)""",
                    (int(settings.enabled), settings.wake_time, settings.bed_time, revision),
                )
            else:
                cursor = connection.execute(
                    """UPDATE automatic_session_settings SET enabled = ?, wake_time = ?, bed_time = ?, revision = ?
                       WHERE id = 1 AND revision = ?""",
                    (int(settings.enabled), settings.wake_time, settings.bed_time, revision, previous.revision),
                )
            if cursor.rowcount != 1:
                raise ValueError("Automatic session settings changed in another window. Reload and try again.")
    return AutomaticSessionSettings(settings.enabled, settings.wake_time, settings.bed_time, revision)


def tracking_bounds(timestamp, wake_time, bed_time):
    wake = datetime.combine(timestamp.date(), time.fromisoformat(wake_time))
    if timestamp < wake:
        wake -= timedelta(days=1)
    bed = datetime.combine(wake.date(), time.fromisoformat(bed_time))
    if bed <= wake:
        bed += timedelta(days=1)
    return wake, bed


def timing_guidance(start, period, wake_time, bed_time, morning_start=None):
    wake, bed = tracking_bounds(start, wake_time, bed_time)
    if period == "morning":
        return "Within preferred window" if wake + timedelta(minutes=30) <= start <= wake + timedelta(hours=2) else "Outside preferred window"
    within_window = bed - timedelta(hours=2) <= start <= bed
    if morning_start is None:
        return "Morning spacing unknown" if within_window else "Outside preferred window; morning spacing unknown"
    if start - morning_start < timedelta(hours=6):
        return "Less than 6 hours after morning" if within_window else "Outside preferred window; less than 6 hours after morning"
    return "Within preferred window" if within_window else "Outside preferred window"


def assign_new_device_readings(connection, added):
    row = connection.execute(
        "SELECT enabled, wake_time, bed_time FROM automatic_session_settings WHERE id = 1"
    ).fetchone()
    if row is None:
        return
    if row[0] not in (0, 1):
        raise ValueError("The saved automatic session setting is invalid.")
    settings = AutomaticSessionSettings(bool(row[0]), row[1], row[2])
    validate_settings(settings)
    if not settings.enabled:
        return
    for reading_id, value in sorted(added, key=lambda item: item[1]):
        timestamp = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        wake, _ = tracking_bounds(timestamp, settings.wake_time, settings.bed_time)
        candidates = connection.execute(
            """SELECT s.session_id, s.status, MIN(r.datetime), s.session_date, a.wake_time, a.bed_time
               FROM automatic_sessions a JOIN sessions s ON s.session_id = a.session_id
               JOIN session_readings sr ON sr.session_id = s.session_id
               JOIN readings r ON r.reading_id = sr.reading_id
               GROUP BY s.session_id
               HAVING SUM(CASE WHEN r.datetime BETWEEN ? AND ? THEN 1 ELSE 0 END) > 0""",
            ((timestamp - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S"),
             (timestamp + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")),
        ).fetchall()
        nearby = []
        for candidate in candidates:
            _, _, _, day, saved_wake, saved_bed = candidate
            validate_settings(AutomaticSessionSettings(True, saved_wake, saved_bed))
            if tracking_bounds(timestamp, saved_wake, saved_bed)[0].date().isoformat() == day:
                nearby.append(candidate)
        if len(nearby) > 1:
            continue
        if nearby:
            session_id, status, first, _, _, _ = nearby[0]
            if status == "completed" or value < first:
                continue
        else:
            period = "morning" if timestamp < wake + timedelta(hours=6) else "evening"
            cursor = connection.execute(
                "INSERT INTO sessions (session_date, period, revision) VALUES (?, ?, ?)",
                (wake.date().isoformat(), period, uuid.uuid4().hex),
            )
            session_id = cursor.lastrowid
            connection.execute(
                "INSERT INTO automatic_sessions (session_id, wake_time, bed_time) VALUES (?, ?, ?)",
                (session_id, settings.wake_time, settings.bed_time),
            )
        connection.execute(
            "INSERT INTO session_readings (reading_id, session_id) VALUES (?, ?)",
            (reading_id, session_id),
        )
