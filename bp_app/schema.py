"""Versioned SQLite schema and safe migration of existing readings."""

import sqlite3
import uuid
from contextlib import closing


SCHEMA_VERSION = 12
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
_SECONDARY_MARKERS = {}


def database_is_required(path):
    marker = path.with_name(f".{path.name}.required")
    secondary = _SECONDARY_MARKERS.get(path.resolve())
    return marker.exists() or (secondary is not None and secondary.exists())


def database_available(path):
    if path.is_file():
        return True
    if path.exists():
        raise OSError(f"Database path is not a file: {path}")
    if database_is_required(path):
        raise FileNotFoundError(
            f"The existing readings database is missing: {path}. "
            "Do not create a new database; restore a verified backup."
        )
    return False


def mark_database_required(path, safety_folder=None):
    if not path.is_file():
        raise FileNotFoundError(f"Readings database not found: {path}")
    markers = [path.with_name(f".{path.name}.required")]
    if safety_folder is not None:
        safety_folder.mkdir(parents=True, exist_ok=True)
        markers.append(safety_folder / ".primary-database-required")
    for marker in markers:
        try:
            with marker.open("x", encoding="utf-8") as file:
                file.write("Mea Tabula readings database has been initialized.\n")
        except FileExistsError:
            if not marker.is_file():
                raise OSError(f"Database marker is not a file: {marker}")
    if safety_folder is not None:
        _SECONDARY_MARKERS[path.resolve()] = markers[-1]


def connect_database(path, *, read_only=False):
    if read_only:
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    elif database_is_required(path):
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=15)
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


def backup_v3_database(connection, path):
    return backup_database(connection, path, "pre-targets")


def backup_v4_database(connection, path):
    return backup_database(connection, path, "pre-session-lifecycle")


def backup_v5_database(connection, path):
    return backup_database(connection, path, "pre-personal-details")


def backup_v6_database(connection, path):
    return backup_database(connection, path, "pre-gp-details")


def backup_v7_database(connection, path):
    return backup_database(connection, path, "pre-gp-name")


def backup_v8_database(connection, path):
    return backup_database(connection, path, "pre-medication")


def backup_v9_database(connection, path):
    return backup_database(connection, path, "pre-manual-readings")


def backup_v10_database(connection, path):
    return backup_database(connection, path, "pre-csv-import")


def backup_v11_database(connection, path):
    return backup_database(connection, path, "pre-auto-sessions")


def validate_session_schema(connection, version):
    tables = {
        row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    expected_tables = {"readings", "sessions", "session_readings"}
    if version >= 3:
        expected_tables.update(("measurement_notes", "note_audit"))
    if version >= 4:
        expected_tables.add("personal_targets")
    if version >= 6:
        expected_tables.add("personal_details")
    if version >= 7:
        expected_tables.add("gp_details")
    if version >= 9:
        expected_tables.update(("medications", "medication_events"))
    if version >= 10:
        expected_tables.add("manual_readings")
    if version >= 11:
        expected_tables.add("imported_readings")
    if version >= 12:
        expected_tables.update(("automatic_session_settings", "automatic_sessions"))
    if tables != expected_tables:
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
    if version >= 3:
        expected.update({
            "measurement_notes": (
                ("reading_id", "INTEGER", 1, 1),
                ("note_text", "TEXT", 1, 0),
                ("revision", "TEXT", 1, 0),
                ("created_utc", "TEXT", 1, 0),
                ("updated_utc", "TEXT", 1, 0),
            ),
            "note_audit": (
                ("audit_id", "INTEGER", 0, 1),
                ("reading_id", "INTEGER", 1, 0),
                ("action", "TEXT", 1, 0),
                ("occurred_utc", "TEXT", 1, 0),
            ),
        })
    if version >= 4:
        expected["personal_targets"] = (
            ("id", "INTEGER", 0, 1),
            ("systolic_lower", "INTEGER", 1, 0),
            ("systolic_upper", "INTEGER", 1, 0),
            ("diastolic_lower", "INTEGER", 1, 0),
            ("diastolic_upper", "INTEGER", 1, 0),
            ("revision", "TEXT", 1, 0),
            ("updated_utc", "TEXT", 1, 0),
        )
    if version >= 5:
        expected["sessions"] += (
            ("status", "TEXT", 1, 0),
            ("finished_utc", "TEXT", 0, 0),
            ("revision", "TEXT", 1, 0),
        )
    if version >= 6:
        expected["personal_details"] = (
            ("id", "INTEGER", 0, 1),
            *((name, "TEXT", 1, 0) for name in (
                "name", "date_of_birth", "address_line_1", "address_line_2", "town_city",
                "county", "postcode", "telephone", "email", "chi_number", "health_reference",
                "revision", "updated_utc",
            )),
        )
    if version >= 7:
        expected["gp_details"] = (
            ("id", "INTEGER", 0, 1),
            *((name, "TEXT", 1, 0) for name in (
                "practice_name", "address_line_1", "address_line_2", "town_city",
                "county", "postcode", "telephone", "email", "revision", "updated_utc",
            )),
        )
    if version >= 8:
        expected["gp_details"] += (("practitioner_name", "TEXT", 1, 0),)
    if version >= 9:
        expected["medications"] = (
            ("medication_id", "INTEGER", 0, 1),
            *((name, "TEXT", 1, 0) for name in (
                "name", "strength", "schedule", "start_date", "end_date", "status",
                "revision", "created_utc", "updated_utc",
            )),
        )
        expected["medication_events"] = (
            ("event_id", "INTEGER", 0, 1),
            ("medication_id", "INTEGER", 1, 0),
            *((name, "TEXT", 1, 0) for name in (
                "event_date", "reported_status", "actual_time", "notes", "revision", "created_utc", "updated_utc",
            )),
        )
    if version >= 10:
        expected["manual_readings"] = (("reading_id", "INTEGER", 0, 1),)
    if version >= 11:
        expected["imported_readings"] = (
            ("reading_id", "INTEGER", 0, 1),
            ("movement_recorded", "INTEGER", 1, 0),
            ("heartbeat_recorded", "INTEGER", 1, 0),
        )
    if version >= 12:
        expected["automatic_session_settings"] = (
            ("id", "INTEGER", 0, 1),
            ("enabled", "INTEGER", 1, 0),
            ("wake_time", "TEXT", 1, 0),
            ("bed_time", "TEXT", 1, 0),
            ("revision", "TEXT", 1, 0),
        )
        expected["automatic_sessions"] = (
            ("session_id", "INTEGER", 0, 1),
            ("wake_time", "TEXT", 1, 0),
            ("bed_time", "TEXT", 1, 0),
        )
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


def validate_current_database(path):
    with closing(connect_database(path, read_only=True)) as connection:
        if (connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION
                or connection.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID):
            raise sqlite3.DatabaseError("Unrecognized database version or application ID.")
        validate_session_schema(connection, SCHEMA_VERSION)
        triggers = {
            row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
        }
        required = {
            "gp_details_guard", "measurement_notes_guard", "measurement_notes_no_replace",
            "medication_events_update_guard", "medications_update_guard",
            "note_audit_created", "note_audit_updated", "note_audit_deleted",
            "note_audit_no_delete", "note_audit_no_replace", "note_audit_no_update",
            "personal_details_guard", "personal_targets_guard", "sessions_update_guard",
            *(f"session_readings_completed_{action}" for action in ("insert", "update", "delete")),
            *(f"session_readings_revision_{action}" for action in ("insert", "update", "delete")),
            *(f"medication_events_revision_{action}" for action in ("insert", "update", "delete")),
        }
        if missing := required - triggers:
            raise sqlite3.DatabaseError(
                "Database safety triggers are missing: " + ", ".join(sorted(missing))
            )
        unique_timestamp = any(
            row[2] and not row[4] and tuple(
                column[0] for column in connection.execute("SELECT name FROM pragma_index_info(?)", (row[1],))
            ) == ("datetime",)
            for row in connection.execute("PRAGMA index_list(readings)")
        )
        if not unique_timestamp:
            raise sqlite3.DatabaseError("Database timestamp uniqueness constraint is missing.")
        expected_foreign_keys = {
            "session_readings": {("sessions", "session_id", "session_id", "RESTRICT", "RESTRICT"),
                                 ("readings", "reading_id", "reading_id", "RESTRICT", "RESTRICT")},
            "measurement_notes": {("readings", "reading_id", "reading_id", "RESTRICT", "RESTRICT")},
            "note_audit": {("readings", "reading_id", "reading_id", "RESTRICT", "RESTRICT")},
            "medication_events": {("medications", "medication_id", "medication_id", "NO ACTION", "RESTRICT")},
            "manual_readings": {("readings", "reading_id", "reading_id", "NO ACTION", "CASCADE")},
            "imported_readings": {("readings", "reading_id", "reading_id", "NO ACTION", "CASCADE")},
            "automatic_sessions": {("sessions", "session_id", "session_id", "NO ACTION", "CASCADE")},
        }
        for table, expected in expected_foreign_keys.items():
            actual = {tuple(row[2:7]) for row in connection.execute(f"PRAGMA foreign_key_list({table})")}
            if actual != expected:
                raise sqlite3.DatabaseError(f"Database foreign-key definitions are invalid for {table}.")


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


def migrate_v3_to_v4(connection):
    connection.execute(
        """CREATE TABLE personal_targets (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            systolic_lower INTEGER NOT NULL CHECK (typeof(systolic_lower) = 'integer' AND systolic_lower > 0),
            systolic_upper INTEGER NOT NULL CHECK (typeof(systolic_upper) = 'integer' AND systolic_upper > 0),
            diastolic_lower INTEGER NOT NULL CHECK (typeof(diastolic_lower) = 'integer' AND diastolic_lower > 0),
            diastolic_upper INTEGER NOT NULL CHECK (typeof(diastolic_upper) = 'integer' AND diastolic_upper > 0),
            revision TEXT NOT NULL CHECK (length(revision) = 32),
            updated_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
            CHECK (systolic_lower <= systolic_upper),
            CHECK (diastolic_lower <= diastolic_upper)
        )"""
    )
    connection.execute(
        """CREATE TRIGGER personal_targets_guard BEFORE UPDATE ON personal_targets
           WHEN NEW.id != OLD.id OR NEW.revision = OLD.revision
           BEGIN SELECT RAISE(ABORT, 'Invalid target update'); END"""
    )


def migrate_v4_to_v5(connection):
    connection.execute(
        """ALTER TABLE sessions ADD COLUMN status TEXT NOT NULL DEFAULT 'in_progress'
           CHECK (status IN ('in_progress', 'completed'))"""
    )
    connection.execute(
        """ALTER TABLE sessions ADD COLUMN finished_utc TEXT
           CHECK ((status = 'in_progress' AND finished_utc IS NULL)
               OR (status = 'completed' AND finished_utc IS NOT NULL AND length(trim(finished_utc)) > 0))"""
    )
    connection.execute(
        """ALTER TABLE sessions ADD COLUMN revision TEXT NOT NULL DEFAULT '00000000000000000000000000000000'
           CHECK (length(revision) = 32)"""
    )
    connection.execute(
        """CREATE TRIGGER sessions_update_guard BEFORE UPDATE ON sessions
           WHEN NEW.session_id != OLD.session_id OR NEW.created_utc != OLD.created_utc
                OR NEW.revision = OLD.revision
           BEGIN SELECT RAISE(ABORT, 'Invalid session update'); END"""
    )
    connection.execute(
        """CREATE TRIGGER session_readings_completed_insert BEFORE INSERT ON session_readings
           WHEN EXISTS (SELECT 1 FROM sessions WHERE session_id = NEW.session_id AND status = 'completed')
             OR EXISTS (SELECT 1 FROM session_readings sr JOIN sessions s ON s.session_id = sr.session_id
                        WHERE sr.reading_id = NEW.reading_id AND s.status = 'completed')
           BEGIN SELECT RAISE(ABORT, 'Resume completed sessions before changing assignments'); END"""
    )
    connection.execute(
        """CREATE TRIGGER session_readings_completed_delete BEFORE DELETE ON session_readings
           WHEN EXISTS (SELECT 1 FROM sessions WHERE session_id = OLD.session_id AND status = 'completed')
           BEGIN SELECT RAISE(ABORT, 'Resume completed sessions before changing assignments'); END"""
    )
    connection.execute(
        """CREATE TRIGGER session_readings_completed_update BEFORE UPDATE ON session_readings
           WHEN EXISTS (SELECT 1 FROM sessions
                        WHERE session_id IN (OLD.session_id, NEW.session_id) AND status = 'completed')
           BEGIN SELECT RAISE(ABORT, 'Resume completed sessions before changing assignments'); END"""
    )
    for action, sessions in (
        ("INSERT", "session_id = NEW.session_id"),
        ("DELETE", "session_id = OLD.session_id"),
        ("UPDATE", "session_id IN (OLD.session_id, NEW.session_id)"),
    ):
        connection.execute(
            f"""CREATE TRIGGER session_readings_revision_{action.lower()} AFTER {action} ON session_readings
                BEGIN UPDATE sessions SET revision = lower(hex(randomblob(16))) WHERE {sessions}; END"""
        )


def migrate_v5_to_v6(connection):
    connection.execute(
        """CREATE TABLE personal_details (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            name TEXT NOT NULL CHECK (length(trim(name)) > 0),
            date_of_birth TEXT NOT NULL CHECK (length(date_of_birth) = 10),
            address_line_1 TEXT NOT NULL CHECK (length(trim(address_line_1)) > 0),
            address_line_2 TEXT NOT NULL,
            town_city TEXT NOT NULL CHECK (length(trim(town_city)) > 0),
            county TEXT NOT NULL,
            postcode TEXT NOT NULL CHECK (length(trim(postcode)) > 0),
            telephone TEXT NOT NULL CHECK (length(trim(telephone)) > 0),
            email TEXT NOT NULL,
            chi_number TEXT NOT NULL,
            health_reference TEXT NOT NULL,
            revision TEXT NOT NULL CHECK (length(revision) = 32),
            updated_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )"""
    )
    connection.execute(
        """CREATE TRIGGER personal_details_guard BEFORE UPDATE ON personal_details
           WHEN NEW.id != OLD.id OR NEW.revision = OLD.revision
           BEGIN SELECT RAISE(ABORT, 'Invalid personal details update'); END"""
    )


def migrate_v6_to_v7(connection):
    connection.execute(
        """CREATE TABLE gp_details (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            practice_name TEXT NOT NULL,
            address_line_1 TEXT NOT NULL,
            address_line_2 TEXT NOT NULL,
            town_city TEXT NOT NULL,
            county TEXT NOT NULL,
            postcode TEXT NOT NULL,
            telephone TEXT NOT NULL,
            email TEXT NOT NULL,
            revision TEXT NOT NULL CHECK (length(revision) = 32),
            updated_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )"""
    )
    connection.execute(
        """CREATE TRIGGER gp_details_guard BEFORE UPDATE ON gp_details
           WHEN NEW.id != OLD.id OR NEW.revision = OLD.revision
           BEGIN SELECT RAISE(ABORT, 'Invalid GP details update'); END"""
    )


def migrate_v7_to_v8(connection):
    connection.execute("ALTER TABLE gp_details ADD COLUMN practitioner_name TEXT NOT NULL DEFAULT ''")


def migrate_v8_to_v9(connection):
    connection.execute(
        """CREATE TABLE medications (
            medication_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL CHECK (length(trim(name)) > 0),
            strength TEXT NOT NULL,
            schedule TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('active', 'archived')),
            revision TEXT NOT NULL CHECK (length(revision) = 32),
            created_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
            updated_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )"""
    )
    connection.execute(
        """CREATE TABLE medication_events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            medication_id INTEGER NOT NULL REFERENCES medications(medication_id) ON DELETE RESTRICT,
            event_date TEXT NOT NULL,
            reported_status TEXT NOT NULL CHECK (reported_status IN ('taken', 'not_taken', 'unsure')),
            actual_time TEXT NOT NULL,
            notes TEXT NOT NULL,
            revision TEXT NOT NULL CHECK (length(revision) = 32),
            created_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
            updated_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )"""
    )
    for table, key in (("medications", "medication_id"), ("medication_events", "event_id")):
        connection.execute(
            f"""CREATE TRIGGER {table}_update_guard BEFORE UPDATE ON {table}
                WHEN NEW.{key} != OLD.{key} OR NEW.created_utc != OLD.created_utc
                     OR NEW.revision = OLD.revision
                BEGIN SELECT RAISE(ABORT, 'Invalid medication record update'); END"""
        )
    for action, condition in (
        ("INSERT", "medication_id = NEW.medication_id"),
        ("DELETE", "medication_id = OLD.medication_id"),
        ("UPDATE", "medication_id IN (OLD.medication_id, NEW.medication_id)"),
    ):
        connection.execute(
            f"""CREATE TRIGGER medication_events_revision_{action.lower()} AFTER {action} ON medication_events
                BEGIN UPDATE medications SET revision = lower(hex(randomblob(16))) WHERE {condition}; END"""
        )
    connection.execute("CREATE INDEX medication_events_medication_idx ON medication_events(medication_id)")


def migrate_v9_to_v10(connection):
    connection.execute(
        """CREATE TABLE manual_readings (
            reading_id INTEGER PRIMARY KEY REFERENCES readings(reading_id) ON DELETE CASCADE
        )"""
    )


def migrate_v10_to_v11(connection):
    connection.execute(
        """CREATE TABLE imported_readings (
            reading_id INTEGER PRIMARY KEY REFERENCES readings(reading_id) ON DELETE CASCADE,
            movement_recorded INTEGER NOT NULL CHECK (movement_recorded IN (0, 1)),
            heartbeat_recorded INTEGER NOT NULL CHECK (heartbeat_recorded IN (0, 1))
        )"""
    )


def migrate_v11_to_v12(connection):
    connection.execute(
        """CREATE TABLE automatic_session_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
            wake_time TEXT NOT NULL,
            bed_time TEXT NOT NULL,
            revision TEXT NOT NULL CHECK (length(revision) = 32)
        )"""
    )
    connection.execute(
        """CREATE TABLE automatic_sessions (
            session_id INTEGER PRIMARY KEY REFERENCES sessions(session_id) ON DELETE CASCADE,
            wake_time TEXT NOT NULL,
            bed_time TEXT NOT NULL
        )"""
    )


def initialize_database(path):
    database_available(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_database(path)) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        application_id = connection.execute("PRAGMA application_id").fetchone()[0]
        if (version == 0 and application_id == 0
                and database_is_required(path)
                and not validate_legacy_schema(connection)):
            raise sqlite3.DatabaseError(
                "The existing readings database is empty or uninitialized; restore a verified backup."
            )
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
            if version not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11):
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
                    elif version == 2:
                        backup_v2_database(source, path)
                    elif version == 3:
                        backup_v3_database(source, path)
                    elif version == 4:
                        backup_v4_database(source, path)
                    elif version == 5:
                        backup_v5_database(source, path)
                    elif version == 6:
                        backup_v6_database(source, path)
                    elif version == 7:
                        backup_v7_database(source, path)
                    elif version == 8:
                        backup_v8_database(source, path)
                    elif version == 9:
                        backup_v9_database(source, path)
                    elif version == 10:
                        backup_v10_database(source, path)
                    else:
                        backup_v11_database(source, path)
            if version < 2:
                migrate_v1_to_v2(connection)
            if version < 3:
                migrate_v2_to_v3(connection)
            if version < 4:
                migrate_v3_to_v4(connection)
            if version < 5:
                migrate_v4_to_v5(connection)
            if version < 6:
                migrate_v5_to_v6(connection)
            if version < 7:
                migrate_v6_to_v7(connection)
            if version < 8:
                migrate_v7_to_v8(connection)
            if version < 9:
                migrate_v8_to_v9(connection)
            if version < 10:
                migrate_v9_to_v10(connection)
            if version < 11:
                migrate_v10_to_v11(connection)
            migrate_v11_to_v12(connection)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
