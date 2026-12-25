import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from bp_app.paths import prepare_database_path
from bp_app.schema import SCHEMA_VERSION, connect_database, initialize_database, migrate_v2_to_v3, migrate_v3_to_v4
from bp_app.targets import TargetConflictError, Targets, load_targets, parse_targets, save_targets
from tests.test_notes import create_v2_database


def create_v3_database(database):
    create_v2_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            migrate_v2_to_v3(connection)
            connection.execute(
                "INSERT INTO measurement_notes (reading_id, note_text, revision) VALUES (1, ?, ?)",
                ("Existing note", "a" * 32),
            )
            connection.execute("PRAGMA user_version = 3")


class TargetTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "readings.sqlite3"

    def test_create_edit_and_conflict_preserve_saved_targets(self):
        initial = load_targets(self.database)
        self.assertIsNone(initial.targets)
        self.assertFalse(self.database.exists())
        first = save_targets(self.database, initial, Targets(100, 140, 60, 90))
        stale = load_targets(self.database)
        changed = save_targets(self.database, first, Targets(105, 135, 65, 85))
        self.assertNotEqual(first.revision, changed.revision)
        with self.assertRaises(TargetConflictError):
            save_targets(self.database, stale, Targets(110, 150, 70, 95))
        with self.assertRaises(TargetConflictError):
            save_targets(self.database, initial, Targets(110, 150, 70, 95))
        self.assertEqual(load_targets(self.database), changed)

    def test_concurrent_initial_saves_cannot_overwrite_each_other(self):
        initialize_database(self.database)
        snapshot = load_targets(self.database)

        def save(lower):
            try:
                save_targets(self.database, snapshot, Targets(lower, 140, 60, 90))
                return "saved"
            except TargetConflictError:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(save, (100, 110)))
        self.assertCountEqual(results, ("saved", "conflict"))
        self.assertIn(load_targets(self.database).targets.systolic_lower, (100, 110))

    def test_validates_all_four_positive_integer_targets_and_ranges(self):
        self.assertEqual(parse_targets((" 100 ", "100", "60", "90")), Targets(100, 100, 60, 90))
        for values in (
            ("", "140", "60", "90"), ("100", "140", "60"),
            ("0", "140", "60", "90"), ("100.5", "140", "60", "90"),
            ("-1", "140", "60", "90"), ("100", "99", "60", "90"),
            ("100", "140", "91", "90"), ("9223372036854775808", "140", "60", "90"),
            ("1" * 100, "140", "60", "90"),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                parse_targets(values)
        with self.assertRaises(ValueError):
            save_targets(self.database, load_targets(self.database), Targets(0, 140, 60, 90))
        self.assertFalse(self.database.exists())

    def test_database_constraints_reject_invalid_or_multiple_target_sets(self):
        save_targets(self.database, load_targets(self.database), Targets(100, 140, 60, 90))
        with closing(connect_database(self.database)) as connection:
            for statement in (
                "INSERT INTO personal_targets VALUES (2, 100, 140, 60, 90, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 'x')",
                "UPDATE personal_targets SET systolic_lower = 0, revision = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'",
                "UPDATE personal_targets SET systolic_lower = 150, revision = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'",
                "UPDATE personal_targets SET diastolic_lower = 'bad', revision = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'",
                "UPDATE personal_targets SET systolic_lower = 110",
            ):
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(statement)

    def test_v3_migration_backs_up_and_preserves_existing_data(self):
        create_v3_database(self.database)
        initialize_database(self.database)
        with closing(connect_database(self.database, read_only=True)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT note_text FROM measurement_notes").fetchone()[0], "Existing note")
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM note_audit").fetchone()[0], 1)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertIsNone(load_targets(self.database).targets)
        backup = next(Path(self.folder.name).glob("readings.pre-targets-*.sqlite3"))
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertEqual(connection.execute("SELECT note_text FROM measurement_notes").fetchone()[0], "Existing note")

    def test_v3_backup_and_migration_failures_leave_database_unchanged(self):
        for failure in ("backup", "migration"):
            with self.subTest(failure=failure):
                database = Path(self.folder.name) / f"{failure}.sqlite3"
                create_v3_database(database)
                if failure == "backup":
                    target = "bp_app.schema.backup_v3_database"
                    action = OSError("backup failed")
                    error_type = OSError
                else:
                    target = "bp_app.schema.migrate_v3_to_v4"
                    def action(connection):
                        migrate_v3_to_v4(connection)
                        raise sqlite3.OperationalError("migration failed")
                    error_type = sqlite3.OperationalError
                with patch(target, side_effect=action), self.assertRaises(error_type):
                    initialize_database(database)
                with closing(sqlite3.connect(database)) as connection:
                    self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 3)
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
                    self.assertEqual(connection.execute("SELECT note_text FROM measurement_notes").fetchone()[0], "Existing note")
                    self.assertIsNone(connection.execute(
                        "SELECT name FROM sqlite_master WHERE name='personal_targets'"
                    ).fetchone())

    def test_target_migration_backup_moves_with_database(self):
        home = Path(self.folder.name)
        legacy = home / "old"
        legacy.mkdir()
        source = legacy / "readings.sqlite3"
        create_v3_database(source)
        initialize_database(source)
        backup = next(legacy.glob("readings.pre-targets-*.sqlite3"))
        destination = prepare_database_path(home, legacy)
        self.assertEqual((destination.parent / backup.name).read_bytes(), backup.read_bytes())
        self.assertIsNone(load_targets(destination).targets)

    def test_v3_unrecognized_schema_is_not_migrated(self):
        create_v3_database(self.database)
        with closing(connect_database(self.database)) as connection:
            connection.execute("CREATE TABLE unexpected_table (value TEXT)")
        with self.assertRaisesRegex(sqlite3.DatabaseError, "Unrecognized"):
            initialize_database(self.database)
        self.assertFalse(list(Path(self.folder.name).glob("readings.pre-targets-*.sqlite3")))


if __name__ == "__main__":
    unittest.main()
