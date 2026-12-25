"""Versioned SQLite schema and safe migration of existing readings."""

import sqlite3
import uuid
from contextlib import closing


SCHEMA_VERSION = 1
APPLICATION_ID = 0x4D425031
READING_COLUMNS = (
    ("datetime", "TEXT", 1, 1),
    ("sys", "INTEGER", 1, 0),
    ("dia", "INTEGER", 1, 0),
    ("bpm", "INTEGER", 1, 0),
    ("mov", "INTEGER", 1, 0),
    ("ihb", "INTEGER", 1, 0),
)


def connect_database(path, *, read_only=False):
    if read_only:
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    else:
        connection = sqlite3.connect(path, timeout=15)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise sqlite3.DatabaseError("Could not enable foreign-key enforcement.")
    except sqlite3.Error:
        connection.close()
        raise
    return connection


def validate_legacy_schema(connection):
    tables = {
        row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    if tables not in (set(), {"readings"}):
        raise sqlite3.DatabaseError("Unrecognized database schema; migration was not attempted.")
    if "readings" in tables:
        columns = tuple((row[1], row[2].upper(), row[3], row[5]) for row in connection.execute("PRAGMA table_info(readings)"))
        if columns != READING_COLUMNS:
            raise sqlite3.DatabaseError("Unrecognized readings table; migration was not attempted.")
    return "readings" in tables


def backup_legacy_database(connection, path):
    backup = path.with_name(f"{path.stem}.pre-sessions-{uuid.uuid4().hex}.sqlite3")
    with backup.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(backup)) as destination:
            connection.backup(destination)
            if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("Pre-migration backup failed its integrity check.")
    except (OSError, sqlite3.Error):
        backup.unlink(missing_ok=True)
        raise
    return backup


def initialize_database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    existed = path.exists()
    with closing(connect_database(path)) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        application_id = connection.execute("PRAGMA application_id").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise sqlite3.DatabaseError(f"Database schema version {version} is newer than supported.")
        if version == SCHEMA_VERSION:
            if application_id != APPLICATION_ID:
                raise sqlite3.DatabaseError("Unrecognized database application ID.")
            return
        if application_id != 0:
            raise sqlite3.DatabaseError("Unrecognized database application ID.")
        has_readings = validate_legacy_schema(connection)
        if existed and has_readings:
            backup_legacy_database(connection, path)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            application_id = connection.execute("PRAGMA application_id").fetchone()[0]
            if version == SCHEMA_VERSION:
                if application_id != APPLICATION_ID:
                    raise sqlite3.DatabaseError("Unrecognized database application ID.")
                return
            if version != 0 or application_id != 0:
                raise sqlite3.DatabaseError(f"Unsupported database schema version {version}.")
            validate_legacy_schema(connection)
            connection.execute(
                """CREATE TABLE IF NOT EXISTS readings (
                    datetime TEXT PRIMARY KEY NOT NULL,
                    sys INTEGER NOT NULL,
                    dia INTEGER NOT NULL,
                    bpm INTEGER NOT NULL,
                    mov INTEGER NOT NULL,
                    ihb INTEGER NOT NULL
                )"""
            )
            connection.execute(
                """CREATE TABLE sessions (
                    session_id INTEGER PRIMARY KEY,
                    session_date TEXT NOT NULL CHECK (
                        length(session_date) = 10
                        AND date(session_date, '+0 days') IS NOT NULL
                        AND date(session_date, '+0 days') = session_date
                    ),
                    period TEXT NOT NULL CHECK (period IN ('morning', 'evening')),
                    created_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                )"""
            )
            connection.execute(
                """CREATE TABLE session_readings (
                    reading_datetime TEXT PRIMARY KEY NOT NULL
                        REFERENCES readings(datetime) ON UPDATE RESTRICT ON DELETE RESTRICT,
                    session_id INTEGER NOT NULL
                        REFERENCES sessions(session_id) ON UPDATE RESTRICT ON DELETE RESTRICT
                )"""
            )
            connection.execute("CREATE INDEX session_readings_session_idx ON session_readings(session_id)")
            connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
