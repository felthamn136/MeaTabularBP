import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from bp_app.notes import NoteConflictError, delete_note, load_note, save_note
from bp_app.schema import SCHEMA_VERSION, connect_database, initialize_database, migrate_v1_to_v2
from bp_app.storage import archive_readings, load_archive
from tests.test_sessions import FIRST, SECOND, create_v1_database


def create_v2_database(database):
    create_v1_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            migrate_v1_to_v2(connection)
            connection.execute("PRAGMA user_version = 2")


class NoteTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "readings.sqlite3"
        archive_readings(self.database, [FIRST, SECOND])

    def test_create_edit_delete_are_audited_without_storing_note_text(self):
        empty = load_note(self.database, FIRST[0])
        self.assertEqual((empty.text, empty.revision), ("", None))
        created = save_note(self.database, empty, "First note")
        self.assertEqual(load_note(self.database, FIRST[0]), created)
        edited = save_note(self.database, created, "Edited note")
        self.assertEqual(load_note(self.database, FIRST[0]), edited)
        self.assertNotEqual(created.revision, edited.revision)
        deleted = delete_note(self.database, edited)
        self.assertEqual((deleted.text, deleted.revision), ("", None))
        self.assertEqual(len(load_archive(self.database)), 2)
        with closing(connect_database(self.database)) as connection:
            events = connection.execute(
                "SELECT reading_id, action, occurred_utc FROM note_audit ORDER BY audit_id"
            ).fetchall()
            self.assertEqual([row[1] for row in events], ["created", "updated", "deleted"])
            self.assertTrue(all(row[0] == empty.reading_id and row[2].endswith("Z") for row in events))
            self.assertNotIn("note_text", [row[1] for row in connection.execute("PRAGMA table_info(note_audit)")])
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("DELETE FROM readings WHERE reading_id = ?", (empty.reading_id,))
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("DELETE FROM note_audit")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT OR REPLACE INTO note_audit (audit_id, reading_id, action) VALUES (1, ?, 'deleted')",
                    (empty.reading_id,),
                )

    def test_existing_note_cannot_be_replaced_without_an_update_event(self):
        created = save_note(self.database, load_note(self.database, FIRST[0]), "Original")
        with closing(connect_database(self.database)) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT OR REPLACE INTO measurement_notes (reading_id, note_text, revision) VALUES (?, ?, ?)",
                    (created.reading_id, "Replacement", "0" * 32),
                )
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM note_audit").fetchone()[0], 1)
        self.assertEqual(load_note(self.database, FIRST[0]), created)

    def test_conflicts_never_overwrite_another_window_or_recreated_note(self):
        empty = load_note(self.database, FIRST[0])
        created = save_note(self.database, empty, "Original")
        with self.assertRaises(NoteConflictError):
            save_note(self.database, empty, "Stale creation")
        changed = save_note(self.database, created, "Other window")
        with self.assertRaises(NoteConflictError):
            save_note(self.database, created, "Stale edit")
        with self.assertRaises(NoteConflictError):
            delete_note(self.database, created)
        deleted = delete_note(self.database, changed)
        recreated = save_note(self.database, deleted, "Recreated")
        with self.assertRaises(NoteConflictError):
            save_note(self.database, created, "Stale after recreation")
        self.assertEqual(load_note(self.database, FIRST[0]), recreated)
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM note_audit").fetchone()[0], 4)

    def test_invalid_notes_and_failed_audit_are_atomic(self):
        empty = load_note(self.database, FIRST[0])
        for value in ("", " \n\t"):
            with self.assertRaises(ValueError):
                save_note(self.database, empty, value)
        with closing(connect_database(self.database)) as connection:
            connection.execute(
                """CREATE TRIGGER reject_audit BEFORE INSERT ON note_audit
                   BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END"""
            )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "audit unavailable"):
            save_note(self.database, empty, "Must not be saved")
        self.assertEqual(load_note(self.database, FIRST[0]), empty)
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM note_audit").fetchone()[0], 0)

    def test_audit_failure_rolls_back_updates_and_deletes(self):
        created = save_note(self.database, load_note(self.database, FIRST[0]), "Original")
        with closing(connect_database(self.database)) as connection:
            connection.execute(
                """CREATE TRIGGER reject_audit BEFORE INSERT ON note_audit
                   BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END"""
            )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "audit unavailable"):
            save_note(self.database, created, "Edited")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "audit unavailable"):
            delete_note(self.database, created)
        self.assertEqual(load_note(self.database, FIRST[0]), created)
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM note_audit").fetchone()[0], 1)

    def test_concurrent_note_creation_keeps_one_note_and_one_audit_event(self):
        empty = load_note(self.database, FIRST[0])
        barrier = threading.Barrier(2)

        def create(text):
            barrier.wait(timeout=5)
            try:
                save_note(self.database, empty, text)
                return "saved"
            except NoteConflictError:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(create, ("First", "Second")))
        self.assertCountEqual(results, ["saved", "conflict"])
        self.assertIn(load_note(self.database, FIRST[0]).text, ("First", "Second"))
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM note_audit").fetchone()[0], 1)

    def test_v2_migration_preserves_data_and_creates_verified_backup(self):
        database = Path(self.folder.name) / "v2.sqlite3"
        create_v2_database(database)
        initialize_database(database)
        self.assertEqual(len(load_archive(database)), 2)
        with closing(connect_database(database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM measurement_notes").fetchone()[0], 0)
        backup = next(Path(self.folder.name).glob("v2.pre-notes-*.sqlite3"))
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)

    def test_v2_backup_failure_prevents_migration(self):
        database = Path(self.folder.name) / "v2.sqlite3"
        create_v2_database(database)
        with patch("bp_app.schema.backup_v2_database", side_effect=OSError("backup failed")):
            with self.assertRaisesRegex(OSError, "backup failed"):
                initialize_database(database)
        with closing(sqlite3.connect(database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_master WHERE name='measurement_notes'"
            ).fetchone())

    def test_v2_migration_failure_rolls_back_created_tables(self):
        database = Path(self.folder.name) / "v2.sqlite3"
        create_v2_database(database)

        def fail_migration(connection):
            connection.execute("CREATE TABLE interrupted_notes (value TEXT)")
            raise sqlite3.OperationalError("migration interrupted")

        with patch("bp_app.schema.migrate_v2_to_v3", side_effect=fail_migration):
            with self.assertRaisesRegex(sqlite3.OperationalError, "migration interrupted"):
                initialize_database(database)
        with closing(sqlite3.connect(database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_master WHERE name='interrupted_notes'"
            ).fetchone())
        self.assertEqual(len(list(Path(self.folder.name).glob("v2.pre-notes-*.sqlite3"))), 1)


if __name__ == "__main__":
    unittest.main()
