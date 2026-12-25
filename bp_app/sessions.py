"""Explicit session creation, assignment and summary queries."""

import sqlite3
from contextlib import closing
from datetime import date

from .schema import connect_database, initialize_database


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
                "INSERT INTO sessions (session_date, period) VALUES (?, ?)",
                (session_date, period),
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
    if not database.exists():
        return []
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        return connection.execute(
            """SELECT s.session_id, s.session_date, s.period,
                      COUNT(r.datetime), COALESCE(SUM(r.sys), 0),
                      COALESCE(SUM(r.dia), 0), COALESCE(SUM(r.bpm), 0),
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
