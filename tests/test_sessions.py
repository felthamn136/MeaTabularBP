import sqlite3
import shutil
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from bp_app.paths import create_user_backup, prepare_database_path
from bp_app.schema import (
    APPLICATION_ID, SCHEMA_VERSION, connect_database, initialize_database,
    mark_database_required, validate_current_database,
)
from bp_app.sessions import (
    assign_readings, create_session, list_session_readings, list_session_summaries,
    load_session_workspace, unassign_reading,
)
from bp_app.storage import archive_readings, load_archive


FIRST = ("2026-01-01 08:00:00", "130", "60", "56", "0", "1")
SECOND = ("2026-01-01 08:05:00", "132", "65", "60", "0", "1")
SINGLE = ("2026-01-01 11:00:00", "120", "90", "55", "0", "1")


def create_legacy_database(database):
    with closing(sqlite3.connect(database)) as connection:
        with connection:
            connection.execute(
                """CREATE TABLE readings (
                    datetime TEXT PRIMARY KEY NOT NULL,
                    sys INTEGER NOT NULL,
                    dia INTEGER NOT NULL,
                    bpm INTEGER NOT NULL,
                    mov INTEGER NOT NULL,
                    ihb INTEGER NOT NULL
                )"""
            )
            connection.execute("INSERT INTO readings VALUES (?, ?, ?, ?, ?, ?)", FIRST)


def create_v1_database(database):
    create_legacy_database(database)
    with closing(sqlite3.connect(database)) as connection:
        with connection:
            connection.execute(
                "INSERT INTO readings (datetime, sys, dia, bpm, mov, ihb) VALUES (?, ?, ?, ?, ?, ?)",
                SECOND,
            )
            connection.execute(
                """CREATE TABLE sessions (
                    session_id INTEGER PRIMARY KEY,
                    session_date TEXT NOT NULL,
                    period TEXT NOT NULL,
                    created_utc TEXT NOT NULL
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
            connection.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?)",
                (7, "2026-01-01", "morning", "2026-01-01T09:00:00Z"),
            )
            connection.execute("INSERT INTO session_readings VALUES (?, ?)", (FIRST[0], 7))
            connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            connection.execute("PRAGMA user_version = 1")


class DatabaseRelocationTests(unittest.TestCase):
    def test_missing_database_does_not_restore_stale_legacy_or_create_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            legacy = home / "old"
            archive_readings(legacy / "readings.sqlite3", [FIRST])
            destination = prepare_database_path(home, legacy)
            archive_readings(destination, [SECOND])
            mark_database_required(destination, legacy)
            destination.unlink()
            with self.assertRaisesRegex(FileNotFoundError, "existing readings database is missing"):
                prepare_database_path(home, legacy)
            with self.assertRaisesRegex(FileNotFoundError, "existing readings database is missing"):
                load_archive(destination)
            with self.assertRaisesRegex(FileNotFoundError, "existing readings database is missing"):
                archive_readings(destination, [SINGLE])
            self.assertFalse(destination.exists())
            destination.with_name(f".{destination.name}.required").unlink()
            with self.assertRaisesRegex(FileNotFoundError, "existing readings database is missing"):
                load_archive(destination)
            with self.assertRaisesRegex(FileNotFoundError, "existing readings database is missing"):
                archive_readings(destination, [SINGLE])
            with self.assertRaisesRegex(FileNotFoundError, "existing readings database is missing"):
                prepare_database_path(home, legacy)
            self.assertEqual(len(load_archive(legacy / "readings.sqlite3")), 1)

    def test_user_backup_preserves_snapshot_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            source = path / "readings.sqlite3"
            backup = path / "backup.sqlite3"
            archive_readings(source, [FIRST])
            create_user_backup(source, backup)
            archive_readings(source, [SECOND])
            self.assertEqual(load_archive(backup), [(FIRST[0], *(int(v) for v in FIRST[1:]))])
            with self.assertRaises(FileExistsError):
                create_user_backup(source, backup)
            self.assertEqual(len(load_archive(backup)), 1)
            self.assertEqual(len(load_archive(source)), 2)

    def test_backup_can_be_restored_without_overwriting_existing_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            source, backup, previous = path / "readings.sqlite3", path / "backup.sqlite3", path / "previous.sqlite3"
            archive_readings(source, [FIRST])
            mark_database_required(source)
            create_user_backup(source, backup)
            archive_readings(source, [SECOND])
            source.rename(previous)
            shutil.copyfile(backup, source)
            validate_current_database(source)
            self.assertEqual(len(load_archive(source)), 1)
            self.assertEqual(len(load_archive(previous)), 2)
            self.assertEqual(len(load_archive(backup)), 1)

    def test_user_backup_rejects_missing_schema_protection(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            source, backup = path / "readings.sqlite3", path / "backup.sqlite3"
            archive_readings(source, [FIRST])
            with closing(connect_database(source)) as connection, connection:
                connection.execute("DROP TRIGGER measurement_notes_no_replace")
            with self.assertRaisesRegex(sqlite3.DatabaseError, "measurement_notes_no_replace"):
                create_user_backup(source, backup)
            self.assertFalse(backup.exists())
            self.assertEqual(len(load_archive(source)), 1)

    def test_initialized_database_replaced_with_empty_file_is_not_recreated(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            archive_readings(database, [FIRST])
            mark_database_required(database)
            database.write_bytes(b"")
            with self.assertRaisesRegex(sqlite3.DatabaseError, "empty or uninitialized"):
                initialize_database(database)
            self.assertEqual(database.stat().st_size, 0)

    def test_reading_id_migration_backup_is_copied_during_relocation(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            legacy = home / "old"
            legacy.mkdir()
            source = legacy / "readings.sqlite3"
            create_v1_database(source)
            initialize_database(source)
            backup = next(legacy.glob("readings.pre-reading-id-*.sqlite3"))
            destination = prepare_database_path(home, legacy)
            self.assertEqual((destination.parent / backup.name).read_bytes(), backup.read_bytes())
            self.assertEqual(len(load_archive(destination)), 2)

    def test_existing_database_and_backups_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            legacy = home / "old"
            legacy.mkdir()
            source = legacy / "readings.sqlite3"
            create_legacy_database(source)
            initialize_database(source)
            session = create_session(source, "2026-01-01", "morning")
            assign_readings(source, session, [FIRST[0]])
            backup = next(legacy.glob("readings.pre-sessions-*.sqlite3"))

            destination = prepare_database_path(home, legacy)
            self.assertEqual(destination, home / "SQLite_UserDate" / "readings.sqlite3")
            self.assertEqual(load_archive(destination), load_archive(source))
            self.assertEqual(list_session_summaries(destination), list_session_summaries(source))
            self.assertEqual((destination.parent / backup.name).read_bytes(), backup.read_bytes())
            self.assertTrue(source.exists())

            archive_readings(destination, [SECOND])
            self.assertEqual(prepare_database_path(home, legacy), destination)
            self.assertEqual(len(load_archive(destination)), 2)
            self.assertEqual(len(load_archive(source)), 1)

    def test_fresh_install_uses_requested_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            destination = prepare_database_path(home, home / "missing")
            self.assertEqual(destination, home / "SQLite_UserDate" / "readings.sqlite3")
            archive_readings(destination, [FIRST])
            self.assertEqual(len(load_archive(destination)), 1)

    def test_conflicting_backup_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            legacy = home / "old"
            legacy.mkdir()
            source = legacy / "readings.sqlite3"
            create_legacy_database(source)
            initialize_database(source)
            backup = next(legacy.glob("readings.pre-sessions-*.sqlite3"))
            destination_folder = home / "SQLite_UserDate"
            destination_folder.mkdir()
            existing = destination_folder / backup.name
            existing.write_bytes(b"existing file")

            with self.assertRaisesRegex(FileExistsError, "not overwritten"):
                prepare_database_path(home, legacy)
            self.assertEqual(existing.read_bytes(), b"existing file")
            self.assertFalse((destination_folder / "readings.sqlite3").exists())
            self.assertEqual(len(load_archive(source)), 1)

    def test_failed_database_verification_removes_incomplete_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            legacy = home / "old"
            legacy.mkdir()
            source = legacy / "readings.sqlite3"
            archive_readings(source, [FIRST])
            with patch("bp_app.paths.verify_database", side_effect=[None, sqlite3.DatabaseError("verification failed")]):
                with self.assertRaisesRegex(sqlite3.DatabaseError, "verification failed"):
                    prepare_database_path(home, legacy)
            destination_folder = home / "SQLite_UserDate"
            self.assertFalse((destination_folder / "readings.sqlite3").exists())
            self.assertFalse((destination_folder / ".readings-relocation.lock").exists())
            self.assertEqual(len(load_archive(source)), 1)
            self.assertEqual(len(load_archive(prepare_database_path(home, legacy))), 1)

    def test_interrupted_relocation_can_reuse_an_identical_copied_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            legacy = home / "old"
            legacy.mkdir()
            source = legacy / "readings.sqlite3"
            create_legacy_database(source)
            initialize_database(source)
            backup = next(legacy.glob("readings.pre-sessions-*.sqlite3"))
            with patch("bp_app.paths.copy_database", side_effect=OSError("copy failed")):
                with self.assertRaisesRegex(OSError, "copy failed"):
                    prepare_database_path(home, legacy)
            copied_backup = home / "SQLite_UserDate" / backup.name
            self.assertEqual(copied_backup.read_bytes(), backup.read_bytes())
            self.assertEqual(len(load_archive(prepare_database_path(home, legacy))), 1)

    def test_empty_source_database_is_not_treated_as_an_empty_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            legacy = home / "old"
            legacy.mkdir()
            (legacy / "readings.sqlite3").touch()
            with self.assertRaisesRegex(sqlite3.DatabaseError, "recognized readings table"):
                prepare_database_path(home, legacy)
            self.assertFalse((home / "SQLite_UserDate" / "readings.sqlite3").exists())

    def test_relocation_lock_prevents_access_to_incomplete_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            legacy = home / "old"
            legacy.mkdir()
            archive_readings(legacy / "readings.sqlite3", [FIRST])
            destination_folder = home / "SQLite_UserDate"
            destination_folder.mkdir()
            lock = destination_folder / ".readings-relocation.lock"
            lock.touch()
            (destination_folder / "readings.sqlite3").touch()
            with self.assertRaisesRegex(OSError, "needs attention"):
                prepare_database_path(home, legacy)
            self.assertTrue(lock.exists())

    def test_database_snapshot_includes_uncheckpointed_wal(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            legacy = home / "old"
            legacy.mkdir()
            source = legacy / "readings.sqlite3"
            archive_readings(source, [FIRST])
            with closing(sqlite3.connect(source)) as connection:
                self.assertEqual(connection.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
                with connection:
                    connection.execute(
                        "INSERT INTO readings (datetime, sys, dia, bpm, mov, ihb) VALUES (?, ?, ?, ?, ?, ?)",
                        SECOND,
                    )
                self.assertTrue(source.with_name(source.name + "-wal").exists())
                destination = prepare_database_path(home, legacy)
                self.assertEqual(len(load_archive(destination)), 2)


class SessionDatabaseTests(unittest.TestCase):
    def test_new_database_contains_no_user_records(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            initialize_database(database)
            validate_current_database(database)
            with closing(connect_database(database, read_only=True)) as connection:
                tables = [
                    row[0] for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table' "
                        "AND name NOT LIKE 'sqlite_%'"
                    )
                ]
                self.assertIn("readings", tables)
                for table in tables:
                    with self.subTest(table=table):
                        quoted = table.replace('"', '""')
                        self.assertEqual(
                            connection.execute(f'SELECT COUNT(*) FROM "{quoted}"').fetchone()[0],
                            0,
                        )

    def test_large_valid_measurements_do_not_overflow_session_sums(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            maximum = 9223372036854775807
            readings = [
                ("2026-01-01 08:00:00", maximum, 80, 70, 0, 0),
                ("2026-01-01 08:01:00", maximum, 80, 70, 0, 0),
            ]
            archive_readings(database, readings)
            session = create_session(database, "2026-01-01", "morning")
            assign_readings(database, session, [row[0] for row in readings])
            self.assertEqual(list_session_summaries(database)[0][4], maximum * 2)
            self.assertEqual(load_session_workspace(database)[0][0].systolic_sum, maximum * 2)

    def test_current_schema_validation_detects_missing_trigger(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            archive_readings(database, [FIRST])
            validate_current_database(database)
            with closing(connect_database(database)) as connection, connection:
                connection.execute("DROP TRIGGER measurement_notes_no_replace")
            with self.assertRaisesRegex(sqlite3.DatabaseError, "measurement_notes_no_replace"):
                validate_current_database(database)
            self.assertEqual(len(load_archive(database)), 1)

    def test_v1_migration_adds_stable_reading_ids_and_preserves_sessions(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            create_v1_database(database)
            initialize_database(database)
            with closing(connect_database(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
                columns = list(connection.execute("PRAGMA table_info(readings)"))
                self.assertEqual((columns[0][1], columns[0][2], columns[0][5]), ("reading_id", "INTEGER", 1))
                ids = dict(connection.execute("SELECT datetime, reading_id FROM readings"))
                self.assertEqual(len(set(ids.values())), 2)
                self.assertTrue(all(isinstance(value, int) and value > 0 for value in ids.values()))
                self.assertEqual(
                    connection.execute("SELECT reading_id, session_id FROM session_readings").fetchall(),
                    [(ids[FIRST[0]], 7)],
                )
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(list_session_summaries(database), [(7, "2026-01-01", "morning", 1, 130, 60, 56, "single")])
            _, added, duplicates, conflicts = archive_readings(
                database, [FIRST, (FIRST[0], "145", "95", "80", "1", "0")]
            )
            self.assertEqual((added, duplicates, conflicts), (0, 1, 1))
            with closing(connect_database(database)) as connection:
                self.assertEqual(dict(connection.execute("SELECT datetime, reading_id FROM readings")), ids)
            backup = list(Path(folder).glob("readings.pre-reading-id-*.sqlite3"))
            self.assertEqual(len(backup), 1)
            with closing(sqlite3.connect(backup[0])) as connection:
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)
            unassign_reading(database, 7, FIRST[0])
            assign_readings(database, 7, [FIRST[0], SECOND[0]])
            self.assertEqual(list_session_summaries(database)[0][3:7], (2, 262, 125, 116))

    def test_v1_migration_backup_failure_preserves_database(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            create_v1_database(database)
            with patch("bp_app.schema.backup_v1_database", side_effect=OSError("backup failed")):
                with self.assertRaisesRegex(OSError, "backup failed"):
                    initialize_database(database)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)

    def test_v1_migration_failure_rolls_back_schema_and_data(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            create_v1_database(database)

            def fail_migration(connection):
                connection.execute("ALTER TABLE readings RENAME TO interrupted_readings")
                raise sqlite3.OperationalError("migration interrupted")

            with patch("bp_app.schema.migrate_v1_to_v2", side_effect=fail_migration):
                with self.assertRaisesRegex(sqlite3.OperationalError, "migration interrupted"):
                    initialize_database(database)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)
                self.assertIsNone(connection.execute(
                    "SELECT name FROM sqlite_master WHERE name='interrupted_readings'"
                ).fetchone())
            self.assertEqual(len(list(Path(folder).glob("readings.pre-reading-id-*.sqlite3"))), 1)

    def test_v1_migration_rejects_broken_session_references(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            create_v1_database(database)
            with closing(sqlite3.connect(database)) as connection:
                with connection:
                    connection.execute("INSERT INTO session_readings VALUES (?, ?)", ("missing", 7))
            with self.assertRaisesRegex(sqlite3.DatabaseError, "foreign-key check failed"):
                initialize_database(database)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 2)

    def test_concurrent_v1_migrations_create_one_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            create_v1_database(database)
            barrier = threading.Barrier(2)

            def initialize():
                barrier.wait(timeout=5)
                initialize_database(database)

            with ThreadPoolExecutor(max_workers=2) as executor:
                list(executor.map(lambda _: initialize(), range(2)))
            self.assertEqual(len(list(Path(folder).glob("readings.pre-reading-id-*.sqlite3"))), 1)
            self.assertEqual(len(load_archive(database)), 2)
            self.assertEqual(list_session_summaries(database)[0][3], 1)

    def test_v1_migration_backup_includes_uncheckpointed_wal(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            create_v1_database(database)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
                with connection:
                    connection.execute("INSERT INTO readings VALUES (?, ?, ?, ?, ?, ?)", SINGLE)
                self.assertTrue(database.with_name(database.name + "-wal").exists())
                initialize_database(database)
            backup = next(Path(folder).glob("readings.pre-reading-id-*.sqlite3"))
            with closing(sqlite3.connect(backup)) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 3)
            self.assertEqual(len(load_archive(database)), 3)

    def test_existing_database_is_backed_up_and_migrated_without_losing_readings(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            create_legacy_database(database)
            initialize_database(database)
            self.assertEqual(load_archive(database), [("2026-01-01 08:00:00", 130, 60, 56, 0, 1)])
            backups = list(Path(folder).glob("readings.pre-sessions-*.sqlite3"))
            self.assertEqual(len(backups), 1)
            with closing(sqlite3.connect(backups[0])) as backup:
                self.assertEqual(backup.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(backup.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 1)
                self.assertEqual(backup.execute("PRAGMA user_version").fetchone()[0], 0)
            with closing(connect_database(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
                self.assertEqual(connection.execute("PRAGMA application_id").fetchone()[0], APPLICATION_ID)
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            initialize_database(database)
            self.assertEqual(len(list(Path(folder).glob("readings.pre-sessions-*.sqlite3"))), 1)

    def test_sessions_keep_exact_sums_for_single_and_multiple_readings(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            archive_readings(database, [FIRST, SECOND, SINGLE])
            morning = create_session(database, "2026-01-01", "morning")
            single = create_session(database, "2026-01-01", "morning")
            evening = create_session(database, "2026-01-01", "evening")
            assign_readings(database, morning, [FIRST[0], SECOND[0]])
            assign_readings(database, single, [SINGLE[0]])
            self.assertEqual(
                list_session_summaries(database),
                [
                    (morning, "2026-01-01", "morning", 2, 262, 125, 116, "average"),
                    (single, "2026-01-01", "morning", 1, 120, 90, 55, "single"),
                    (evening, "2026-01-01", "evening", 0, 0, 0, 0, "empty"),
                ],
            )

    def test_session_readings_use_explicit_assignments_and_period(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            self.assertEqual(list_session_readings(database, "morning"), [])
            with self.assertRaises(ValueError):
                list_session_readings(database, "afternoon")
            self.assertFalse(database.exists())
            late = ("2026-01-02 21:00:00", "145", "95", "80", "1", "0")
            archive_readings(database, [FIRST, SECOND, SINGLE, late])
            morning = create_session(database, "2026-01-01", "morning")
            other_morning = create_session(database, "2026-01-02", "morning")
            evening = create_session(database, "2026-01-01", "evening")
            assign_readings(database, morning, [SECOND[0]])
            assign_readings(database, other_morning, [late[0]])
            assign_readings(database, evening, [FIRST[0]])
            self.assertEqual(
                list_session_readings(database, "morning"),
                [(SECOND[0], 132, 65, 60, 0, 1), (late[0], 145, 95, 80, 1, 0)],
            )
            self.assertEqual(list_session_readings(database, "evening"), [(FIRST[0], 130, 60, 56, 0, 1)])
            unassign_reading(database, morning, SECOND[0])
            self.assertEqual(list_session_readings(database, "morning"), [(late[0], 145, 95, 80, 1, 0)])

    def test_assignment_is_atomic_unique_and_protects_saved_readings(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            archive_readings(database, [FIRST, SECOND])
            morning = create_session(database, "2026-01-01", "morning")
            evening = create_session(database, "2026-01-01", "evening")
            with self.assertRaises(sqlite3.IntegrityError):
                assign_readings(database, morning, [FIRST[0], "missing"])
            self.assertEqual(list_session_summaries(database)[0][3], 0)
            assign_readings(database, morning, [FIRST[0]])
            with self.assertRaises(sqlite3.IntegrityError):
                assign_readings(database, evening, [FIRST[0]])
            with closing(connect_database(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("INSERT INTO session_readings VALUES (NULL, ?)", (morning,))
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("DELETE FROM sessions WHERE session_id = ?", (morning,))
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("DELETE FROM readings WHERE datetime = ?", (FIRST[0],))
            self.assertEqual(len(load_archive(database)), 2)
            self.assertEqual(list_session_summaries(database)[0][3], 1)
            _, added, duplicates, conflicts = archive_readings(database, [FIRST])
            self.assertEqual((added, duplicates, conflicts), (0, 1, 0))
            self.assertEqual(list_session_summaries(database)[0][3], 1)
            with self.assertRaises(ValueError):
                unassign_reading(database, evening, FIRST[0])
            self.assertEqual(list_session_summaries(database)[0][3], 1)
            unassign_reading(database, morning, FIRST[0])
            assign_readings(database, evening, [FIRST[0]])
            self.assertEqual(len(load_archive(database)), 2)
            self.assertEqual([row[3] for row in list_session_summaries(database)], [0, 1])

    def test_reading_ids_are_not_reused_after_deletion(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            archive_readings(database, [FIRST, SECOND])
            with closing(connect_database(database)) as connection:
                last_id = connection.execute(
                    "SELECT reading_id FROM readings WHERE datetime = ?", (SECOND[0],)
                ).fetchone()[0]
                with connection:
                    connection.execute("DELETE FROM readings WHERE datetime = ?", (SECOND[0],))
            archive_readings(database, [SINGLE])
            with closing(connect_database(database)) as connection:
                new_id = connection.execute(
                    "SELECT reading_id FROM readings WHERE datetime = ?", (SINGLE[0],)
                ).fetchone()[0]
            self.assertGreater(new_id, last_id)

    def test_concurrent_assignments_cannot_share_a_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            archive_readings(database, [FIRST])
            sessions = [
                create_session(database, "2026-01-01", "morning"),
                create_session(database, "2026-01-01", "evening"),
            ]
            barrier = threading.Barrier(2)

            def assign(session_id):
                barrier.wait(timeout=5)
                try:
                    assign_readings(database, session_id, [FIRST[0]])
                    return "assigned"
                except sqlite3.IntegrityError:
                    return "already assigned"

            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(assign, sessions))
            self.assertCountEqual(results, ["assigned", "already assigned"])
            self.assertEqual(sum(row[3] for row in list_session_summaries(database)), 1)

    def test_bad_session_values_do_not_create_database(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            for session_date, period in (
                ("2026-02-30", "morning"),
                ("2026-01-01", "afternoon"),
                ("20260101", "morning"),
            ):
                with self.subTest(session_date=session_date, period=period):
                    with self.assertRaises(ValueError):
                        create_session(database, session_date, period)
            self.assertFalse(database.exists())

    def test_backup_failure_prevents_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            create_legacy_database(database)
            with patch("bp_app.schema.backup_legacy_database", side_effect=OSError("backup failed")):
                with self.assertRaisesRegex(OSError, "backup failed"):
                    initialize_database(database)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 1)
                self.assertIsNone(connection.execute("SELECT name FROM sqlite_master WHERE name='sessions'").fetchone())

    def test_failed_schema_change_rolls_back_without_changing_readings(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            create_legacy_database(database)
            with closing(sqlite3.connect(database)) as connection:
                connection.execute("CREATE INDEX session_readings_session_idx ON readings(sys)")
            with self.assertRaises(sqlite3.OperationalError):
                initialize_database(database)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 0)
                self.assertEqual(connection.execute("PRAGMA application_id").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 1)
                self.assertIsNone(connection.execute("SELECT name FROM sqlite_master WHERE name='sessions'").fetchone())

    def test_rejects_unknown_database_and_newer_schema(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            with closing(sqlite3.connect(database)) as connection:
                connection.execute("CREATE TABLE unrelated (value TEXT)")
            with self.assertRaises(sqlite3.DatabaseError):
                initialize_database(database)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 0)
                self.assertIsNotNone(connection.execute("SELECT name FROM sqlite_master WHERE name='unrelated'").fetchone())
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
            with self.assertRaisesRegex(sqlite3.DatabaseError, "newer than supported"):
                initialize_database(database)

    def test_rejects_schema_version_with_unknown_application_id(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            with closing(sqlite3.connect(database)) as connection:
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            with self.assertRaisesRegex(sqlite3.DatabaseError, "application ID"):
                initialize_database(database)


if __name__ == "__main__":
    unittest.main()
