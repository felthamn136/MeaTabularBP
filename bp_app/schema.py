"""Versioned SQLite schema and safe migration of existing readings."""

import sqlite3
import uuid
from contextlib import closing


SCHEMA_VERSION = 3
APPLICATION_ID = 0x4D425031
READING_COLUMNS = (
    ("datetime", "TEXT", 1, 1),
    ("sys", "INTEGER", 1, 0),
    ("dia", "INTEGER", 1, 0),
    ("bpm", "INTEGER", 1, 0),
    ("mov", "INTEGER", 1, 0),
    ("ihb", "INTEGER", 1, 0),
)
CURRENT_READING_COLUMNS = (
    ("reading_id", "INTEGER", 0, 1),
    ("datetime", "TEXT", 1, 0),
    *READING_COLUMNS[1:],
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


def backup_database(connection, path, purpose):
    backup = path.with_name(f"{path.stem}.{purpose}-{uuid.uuid4().hex}.sqlite3")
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


def backup_legacy_database(connection, path):
    return backup_database(connection, path, "pre-sessions")


def backup_v1_database(connection, path):
    return backup_database(connection, path, "pre-reading-id")


def backup_v2_database(connection, path):
    return backup_database(connection, path, "pre-notes")


def validate_session_schema(connection, version):
    tables = {
        row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    if tables != {"readings", "sessions", "session_readings"}:
        raise sqlite3.DatabaseError(f"Unrecognized version-{version} database schema; migration was not attempted.")
    expected = {
        "readings": READING_COLUMNS if version == 1 else CURRENT_READING_COLUMNS,
        "sessions": (
            ("session_id", "INTEGER", 0, 1),
            ("session_date", "TEXT", 1, 0),
            ("period", "TEXT", 1, 0),
            ("created_utc", "TEXT", 1, 0),
        ),
        "session_readings": (
            ("reading_datetime", "TEXT", 1, 1) if version == 1 else ("reading_id", "INTEGER", 1, 1),
            ("session_id", "INTEGER", 1, 0),
        ),
    }
    for table, columns in expected.items():
        actual = tuple(
            (row[1], row[2].upper(), row[3], row[5])
            for row in connection.execute(f"PRAGMA table_info({table})")
        )
        if actual != columns:
            raise sqlite3.DatabaseError(f"Unrecognized version-{version} {table} table; migration was not attempted.")
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise sqlite3.DatabaseError("Database integrity check failed; migration was not attempted.")
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise sqlite3.DatabaseError("Database foreign-key check failed; migration was not attempted.")


def migrate_v1_to_v2(connection):
    connection.execute(
        """CREATE TABLE readings_new (
            reading_id INTEGER PRIMARY KEY AUTOINCREMENT,
            datetime TEXT NOT NULL UNIQUE,
            sys INTEGER NOT NULL,
            dia INTEGER NOT NULL,
            bpm INTEGER NOT NULL,
            mov INTEGER NOT NULL,
            ihb INTEGER NOT NULL
        )"""
    )
    connection.execute(
        """INSERT INTO readings_new (datetime, sys, dia, bpm, mov, ihb)
           SELECT datetime, sys, dia, bpm, mov, ihb FROM readings ORDER BY datetime"""
    )
    connection.execute(
        """CREATE TABLE session_readings_new (
            reading_id INTEGER NOT NULL PRIMARY KEY
                REFERENCES readings_new(reading_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
            session_id INTEGER NOT NULL
                REFERENCES sessions(session_id) ON UPDATE RESTRICT ON DELETE RESTRICT
        ) WITHOUT ROWID"""
    )
    connection.execute(
        """INSERT INTO session_readings_new (reading_id, session_id)
           SELECT r.reading_id, sr.session_id
           FROM session_readings AS sr
           JOIN readings_new AS r ON r.datetime = sr.reading_datetime"""
    )
    original_count = connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0]
    migrated_count = connection.execute("SELECT COUNT(*) FROM session_readings_new").fetchone()[0]
    if original_count != migrated_count:
        raise sqlite3.DatabaseError("Could not preserve all session assignments during migration.")
    connection.execute("DROP TABLE session_readings")
    connection.execute("DROP TABLE readings")
    connection.execute("ALTER TABLE readings_new RENAME TO readings")
    connection.execute("ALTER TABLE session_readings_new RENAME TO session_readings")
    connection.execute("CREATE INDEX session_readings_session_idx ON session_readings(session_id)")
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise sqlite3.DatabaseError("Database foreign-key check failed after migration.")


def migrate_v2_to_v3(connection):
    connection.execute(
        """CREATE TABLE measurement_notes (
            reading_id INTEGER NOT NULL PRIMARY KEY
                REFERENCES readings(reading_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
            note_text TEXT NOT NULL CHECK (length(trim(note_text)) > 0),
            revision TEXT NOT NULL CHECK (length(revision) = 32),
            created_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
            updated_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        ) WITHOUT ROWID"""
    )
    connection.execute(
        """CREATE TABLE note_audit (
            audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            reading_id INTEGER NOT NULL
                REFERENCES readings(reading_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
            action TEXT NOT NULL CHECK (action IN ('created', 'updated', 'deleted')),
            occurred_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )"""
    )
    connection.execute(
        """CREATE TRIGGER measurement_notes_guard BEFORE UPDATE ON measurement_notes
           WHEN NEW.reading_id != OLD.reading_id OR NEW.created_utc != OLD.created_utc
                OR NEW.revision = OLD.revision
           BEGIN SELECT RAISE(ABORT, 'Invalid note update'); END"""
    )
    connection.execute(
        """CREATE TRIGGER measurement_notes_no_replace BEFORE INSERT ON measurement_notes
           WHEN EXISTS (SELECT 1 FROM measurement_notes WHERE reading_id = NEW.reading_id)
           BEGIN SELECT RAISE(ABORT, 'Update the existing note instead'); END"""
    )
    for action, operation, record in (
        ("created", "INSERT", "NEW"), ("updated", "UPDATE", "NEW"), ("deleted", "DELETE", "OLD")
    ):
        connection.execute(
            f"""CREATE TRIGGER note_audit_{action} AFTER {operation} ON measurement_notes
                BEGIN INSERT INTO note_audit (reading_id, action) VALUES ({record}.reading_id, '{action}'); END"""
        )
    for operation in ("UPDATE", "DELETE"):
        connection.execute(
            f"""CREATE TRIGGER note_audit_no_{operation.lower()} BEFORE {operation} ON note_audit
                BEGIN SELECT RAISE(ABORT, 'Note audit entries are append-only'); END"""
        )
    connection.execute(
        """CREATE TRIGGER note_audit_no_replace BEFORE INSERT ON note_audit
           WHEN EXISTS (SELECT 1 FROM note_audit WHERE audit_id = NEW.audit_id)
           BEGIN SELECT RAISE(ABORT, 'Note audit entries are append-only'); END"""
    )
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise sqlite3.DatabaseError("Database foreign-key check failed after migration.")


def initialize_database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_database(path)) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        application_id = connection.execute("PRAGMA application_id").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise sqlite3.DatabaseError(f"Database schema version {version} is newer than supported.")
        if version == SCHEMA_VERSION:
            if application_id != APPLICATION_ID:
                raise sqlite3.DatabaseError("Unrecognized database application ID.")
            return
        if (version == 0 and application_id != 0) or (version != 0 and application_id != APPLICATION_ID):
            raise sqlite3.DatabaseError("Unrecognized database application ID.")
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            application_id = connection.execute("PRAGMA application_id").fetchone()[0]
            if version == SCHEMA_VERSION:
                if application_id != APPLICATION_ID:
                    raise sqlite3.DatabaseError("Unrecognized database application ID.")
                return
            if version not in (0, 1, 2):
                raise sqlite3.DatabaseError(f"Unsupported database schema version {version}.")
            if (version == 0 and application_id != 0) or (version != 0 and application_id != APPLICATION_ID):
                raise sqlite3.DatabaseError("Unrecognized database application ID.")
            if version == 0:
                has_readings = validate_legacy_schema(connection)
                if has_readings:
                    with closing(connect_database(path, read_only=True)) as source:
                        backup_legacy_database(source, path)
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
            else:
                validate_session_schema(connection, version)
                with closing(connect_database(path, read_only=True)) as source:
                    if version == 1:
                        backup_v1_database(source, path)
                    else:
                        backup_v2_database(source, path)
            if version < 2:
                migrate_v1_to_v2(connection)
            migrate_v2_to_v3(connection)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
