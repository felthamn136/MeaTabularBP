import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from bp_app.notes import load_note, save_note
from bp_app.paths import prepare_database_path
from bp_app.schema import SCHEMA_VERSION, connect_database, initialize_database, migrate_v3_to_v4, migrate_v4_to_v5
from bp_app.session_view import session_result
from bp_app.sessions import (
    SessionConflictError, change_session_status, create_session, delete_session, list_session_readings,
    load_session_workspace, update_session_assignments,
)
from bp_app.storage import archive_readings, load_archive
from tests.test_sessions import FIRST, SECOND, SINGLE
from tests.test_targets import create_v3_database


def create_v4_database(database):
    create_v3_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            migrate_v3_to_v4(connection)
            connection.execute(
                "INSERT INTO personal_targets VALUES (1, 100, 140, 60, 90, ?, '2026-01-01T00:00:00Z')",
                ("b" * 32,),
            )
            connection.execute("PRAGMA user_version = 4")


class SessionMigrationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "readings.sqlite3"

    def test_v4_migration_preserves_data_and_creates_verified_backup(self):
        create_v4_database(self.database)
        initialize_database(self.database)
        with closing(connect_database(self.database, read_only=True)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(connection.execute(
                "SELECT session_id, created_utc, status, finished_utc FROM sessions"
            ).fetchone(), (7, "2026-01-01T09:00:00Z", "in_progress", None))
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT * FROM session_readings").fetchall(), [(1, 7)])
            self.assertEqual(connection.execute("SELECT note_text FROM measurement_notes").fetchone()[0], "Existing note")
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM note_audit").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT systolic_upper FROM personal_targets").fetchone()[0], 140)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        backup = next(Path(self.folder.name).glob("readings.pre-session-lifecycle-*.sqlite3"))
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 4)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT note_text FROM measurement_notes").fetchone()[0], "Existing note")

    def test_backup_or_partial_migration_failure_leaves_original_unchanged(self):
        for failure in ("backup", "migration"):
            database = Path(self.folder.name) / f"{failure}.sqlite3"
            create_v4_database(database)
            if failure == "backup":
                target = "bp_app.schema.backup_v4_database"
                action = OSError("backup failed")
                error = OSError
            else:
                target = "bp_app.schema.migrate_v4_to_v5"

                def action(connection):
                    migrate_v4_to_v5(connection)
                    raise sqlite3.DatabaseError("migration failed")

                error = sqlite3.DatabaseError
            with self.subTest(failure=failure), patch(target, side_effect=action), self.assertRaises(error):
                initialize_database(database)
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 4)
                self.assertEqual(len(connection.execute("PRAGMA table_info(sessions)").fetchall()), 4)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM personal_targets").fetchone()[0], 1)

    def test_unrecognized_v4_schema_is_not_migrated(self):
        create_v4_database(self.database)
        with closing(connect_database(self.database)) as connection:
            connection.execute("DROP TABLE personal_targets")
            connection.commit()
        with self.assertRaisesRegex(sqlite3.DatabaseError, "Unrecognized version-4"):
            initialize_database(self.database)
        self.assertFalse(list(Path(self.folder.name).glob("readings.pre-session-lifecycle-*.sqlite3")))

    def test_relocation_copies_lifecycle_backup(self):
        home = Path(self.folder.name)
        legacy = home / "old"
        legacy.mkdir()
        source = legacy / "readings.sqlite3"
        create_v4_database(source)
        initialize_database(source)
        backup = next(legacy.glob("readings.pre-session-lifecycle-*.sqlite3"))
        destination = prepare_database_path(home, legacy)
        self.assertEqual((destination.parent / backup.name).read_bytes(), backup.read_bytes())

    def test_concurrent_migration_creates_one_backup(self):
        create_v4_database(self.database)
        with ThreadPoolExecutor(max_workers=2) as executor:
            list(executor.map(initialize_database, (self.database, self.database)))
        self.assertEqual(len(list(Path(self.folder.name).glob("readings.pre-session-lifecycle-*.sqlite3"))), 1)


class SessionWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "readings.sqlite3"
        archive_readings(self.database, [FIRST, SECOND, SINGLE])
        self.morning = create_session(self.database, "2026-01-01", "morning")
        self.evening = create_session(self.database, "2026-01-01", "evening")

    def snapshots(self):
        sessions, readings = load_session_workspace(self.database)
        return ({session.session_id: session for session in sessions},
                {reading.timestamp: reading for reading in readings})

    def test_lifecycle_and_whole_number_descriptive_summaries(self):
        sessions, readings = self.snapshots()
        self.assertEqual(session_result(sessions[self.morning]), "No measurements")
        update_session_assignments(self.database, [readings[FIRST[0]]], sessions[self.morning])
        sessions, readings = self.snapshots()
        self.assertEqual(session_result(sessions[self.morning]), "Single reading: 130/60 mmHg, pulse 56 bpm")
        update_session_assignments(self.database, [readings[SECOND[0]]], sessions[self.morning])
        sessions, readings = self.snapshots()
        self.assertEqual(session_result(sessions[self.morning]), "Average of 2: 131/63 mmHg, pulse 58 bpm")
        started = sessions[self.morning].created_utc
        change_session_status(self.database, sessions[self.morning], "completed")
        sessions, readings = self.snapshots()
        self.assertEqual(sessions[self.morning].status, "completed")
        self.assertIsNotNone(sessions[self.morning].finished_utc)
        with self.assertRaisesRegex(ValueError, "Resume"):
            update_session_assignments(self.database, [readings[FIRST[0]]], None)
        change_session_status(self.database, sessions[self.morning], "in_progress")
        sessions, readings = self.snapshots()
        self.assertEqual((sessions[self.morning].created_utc, sessions[self.morning].finished_utc), (started, None))
        update_session_assignments(self.database, [readings[FIRST[0]]], None)
        self.assertEqual(len(list_session_readings(self.database, "morning")), 1)
        self.assertEqual(len(load_archive(self.database)), 3)

    def test_completed_session_protects_direct_assignment_operations(self):
        sessions, readings = self.snapshots()
        update_session_assignments(self.database, [readings[FIRST[0]]], sessions[self.morning])
        sessions, readings = self.snapshots()
        change_session_status(self.database, sessions[self.morning], "completed")
        with closing(connect_database(self.database)) as connection:
            for statement, values in (
                ("DELETE FROM session_readings WHERE reading_id = ?", (readings[FIRST[0]].reading_id,)),
                ("UPDATE session_readings SET session_id = ? WHERE reading_id = ?", (self.evening, readings[FIRST[0]].reading_id)),
                ("INSERT OR REPLACE INTO session_readings VALUES (?, ?)", (readings[FIRST[0]].reading_id, self.evening)),
                ("INSERT INTO session_readings VALUES (?, ?)", (readings[SECOND[0]].reading_id, self.morning)),
            ):
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(statement, values)

    def test_batch_is_atomic_if_any_reading_cannot_be_moved(self):
        sessions, readings = self.snapshots()
        update_session_assignments(self.database, [readings[FIRST[0]]], sessions[self.morning])
        sessions, readings = self.snapshots()
        change_session_status(self.database, sessions[self.morning], "completed")
        sessions, readings = self.snapshots()
        with self.assertRaisesRegex(ValueError, "Resume"):
            update_session_assignments(self.database, [readings[SECOND[0]], readings[FIRST[0]]], sessions[self.evening])
        after_sessions, after_readings = self.snapshots()
        self.assertIsNone(after_readings[SECOND[0]].session_id)
        self.assertEqual(after_readings[FIRST[0]].session_id, self.morning)
        self.assertEqual(after_sessions[self.evening].revision, sessions[self.evening].revision)

    def test_stale_session_and_assignment_edits_are_rejected(self):
        sessions, readings = self.snapshots()
        update_session_assignments(self.database, [readings[FIRST[0]]], sessions[self.morning])
        with self.assertRaises(SessionConflictError):
            change_session_status(self.database, sessions[self.morning], "completed")
        with self.assertRaises(SessionConflictError):
            update_session_assignments(self.database, [readings[FIRST[0]]], sessions[self.evening])
        self.assertEqual(self.snapshots()[1][FIRST[0]].session_id, self.morning)

    def test_concurrent_reassignment_has_one_winner(self):
        sessions, readings = self.snapshots()

        def assign(session_id):
            try:
                update_session_assignments(self.database, [readings[FIRST[0]]], sessions[session_id])
                return "saved"
            except SessionConflictError:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertCountEqual(executor.map(assign, (self.morning, self.evening)), ("saved", "conflict"))
        self.assertIn(self.snapshots()[1][FIRST[0]].session_id, (self.morning, self.evening))

    def test_assignment_move_away_and_back_invalidates_stale_snapshot(self):
        sessions, readings = self.snapshots()
        update_session_assignments(self.database, [readings[FIRST[0]]], sessions[self.morning])
        sessions, readings = self.snapshots()
        stale = readings[FIRST[0]]
        update_session_assignments(self.database, [stale], sessions[self.evening])
        sessions, readings = self.snapshots()
        update_session_assignments(self.database, [readings[FIRST[0]]], sessions[self.morning])
        with self.assertRaises(SessionConflictError):
            update_session_assignments(self.database, [stale], None)
        self.assertEqual(self.snapshots()[1][FIRST[0]].session_id, self.morning)

    def test_multiple_readings_can_be_moved_together(self):
        sessions, readings = self.snapshots()
        update_session_assignments(self.database, [readings[FIRST[0]], readings[SECOND[0]]], sessions[self.morning])
        sessions, readings = self.snapshots()
        self.assertEqual(update_session_assignments(
            self.database, [readings[FIRST[0]], readings[SECOND[0]]], sessions[self.evening]
        ), 2)
        self.assertEqual(len(list_session_readings(self.database, "morning")), 0)
        self.assertEqual(len(list_session_readings(self.database, "evening")), 2)

    def test_deletion_unclassifies_readings_without_changing_readings_or_notes(self):
        sessions, readings = self.snapshots()
        note = save_note(self.database, load_note(self.database, FIRST[0]), "Test note")
        update_session_assignments(self.database, [readings[FIRST[0]], readings[SECOND[0]]], sessions[self.morning])
        sessions, readings = self.snapshots()
        update_session_assignments(self.database, [readings[SINGLE[0]]], sessions[self.evening])
        sessions, readings = self.snapshots()
        original_readings = load_archive(self.database)
        delete_session(self.database, sessions[self.morning])
        sessions, readings = self.snapshots()
        self.assertNotIn(self.morning, sessions)
        self.assertIsNone(readings[FIRST[0]].session_id)
        self.assertIsNone(readings[SECOND[0]].session_id)
        self.assertEqual(readings[SINGLE[0]].session_id, self.evening)
        self.assertEqual(load_archive(self.database), original_readings)
        self.assertEqual(load_note(self.database, FIRST[0]), note)
        self.assertEqual(list_session_readings(self.database, "morning"), [])
        self.assertEqual(len(list_session_readings(self.database, "evening")), 1)

    def test_deleting_completed_session_is_atomic_if_deletion_fails(self):
        sessions, readings = self.snapshots()
        update_session_assignments(self.database, [readings[FIRST[0]]], sessions[self.morning])
        sessions, _ = self.snapshots()
        change_session_status(self.database, sessions[self.morning], "completed")
        sessions, _ = self.snapshots()
        completed = sessions[self.morning]
        with closing(connect_database(self.database)) as connection:
            connection.execute(
                """CREATE TRIGGER reject_test_session_delete BEFORE DELETE ON sessions
                   BEGIN SELECT RAISE(ABORT, 'delete failed'); END"""
            )
            connection.commit()
        with self.assertRaisesRegex(sqlite3.IntegrityError, "delete failed"):
            delete_session(self.database, completed)
        sessions, readings = self.snapshots()
        self.assertEqual(sessions[self.morning], completed)
        self.assertEqual(readings[FIRST[0]].session_id, self.morning)
        with closing(connect_database(self.database)) as connection:
            connection.execute("DROP TRIGGER reject_test_session_delete")
            connection.commit()
        delete_session(self.database, completed)
        sessions, readings = self.snapshots()
        self.assertNotIn(self.morning, sessions)
        self.assertIsNone(readings[FIRST[0]].session_id)

    def test_delete_empty_session_and_reject_stale_snapshot(self):
        sessions, readings = self.snapshots()
        empty = sessions[self.evening]
        update_session_assignments(self.database, [readings[FIRST[0]]], sessions[self.morning])
        with self.assertRaises(SessionConflictError):
            delete_session(self.database, sessions[self.morning])
        self.assertEqual(self.snapshots()[1][FIRST[0]].session_id, self.morning)
        delete_session(self.database, empty)
        self.assertNotIn(self.evening, self.snapshots()[0])
