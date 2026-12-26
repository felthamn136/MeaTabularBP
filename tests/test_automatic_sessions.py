import sqlite3
import shutil
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from bp_app.automatic_sessions import (
    AutomaticSessionSettings, load_settings, save_settings, timing_guidance,
)
from bp_app.home_assessment import build_assessment, load_assessment_readings
from bp_app.manual_entry import ManualMeasurement, save_manual_measurements
from bp_app.paths import prepare_database_path
from bp_app.schema import initialize_database, validate_current_database, validate_session_schema
from bp_app.sessions import assign_readings, change_session_status, create_session, load_session_workspace
from bp_app.storage import archive_readings


def reading(timestamp):
    return (timestamp, 120, 80, 70, 0, 0)


class AutomaticSessionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "readings.sqlite3"

    def enable(self, wake="18:00", bed="10:00"):
        previous = load_settings(self.database)
        return save_settings(self.database, previous, AutomaticSessionSettings(True, wake, bed))

    def test_opt_in_and_overnight_grouping(self):
        archive_readings(self.database, [reading("2026-01-01 17:00:00")])
        self.enable()
        values = [
            reading("2026-01-01 23:59:00"), reading("2026-01-02 00:01:00"),
            reading("2026-01-02 08:00:00"), reading("2026-01-02 08:30:00"),
            reading("2026-01-02 09:00:01"),
        ]
        archive_readings(self.database, list(reversed(values)))
        sessions, readings = load_session_workspace(self.database)
        self.assertEqual(len(sessions), 3)
        self.assertEqual([(s.session_date, s.period, s.reading_count) for s in reversed(sessions)], [
            ("2026-01-01", "morning", 2), ("2026-01-01", "evening", 2),
            ("2026-01-01", "evening", 1),
        ])
        self.assertIsNone(next(r for r in readings if r.timestamp.endswith("17:00:00")).session_id)
        archive_readings(self.database, values)
        self.assertEqual(len(load_session_workspace(self.database)[0]), 3)

    def test_completed_and_older_bursts_are_not_changed(self):
        self.enable("07:00", "23:00")
        archive_readings(self.database, [reading("2026-01-01 08:00:00")])
        session = load_session_workspace(self.database)[0][0]
        change_session_status(self.database, session, "completed")
        archive_readings(self.database, [reading("2026-01-01 08:01:00")])
        sessions, readings = load_session_workspace(self.database)
        self.assertEqual(sessions[0].reading_count, 1)
        self.assertIsNone(next(r for r in readings if r.timestamp.endswith("08:01:00")).session_id)
        change_session_status(self.database, sessions[0], "in_progress")
        archive_readings(self.database, [reading("2026-01-01 07:59:00")])
        sessions, readings = load_session_workspace(self.database)
        self.assertEqual(sessions[0].reading_count, 1)
        self.assertIsNone(next(r for r in readings if r.timestamp.endswith("07:59:00")).session_id)

    def test_settings_change_preserves_existing_session(self):
        original = self.enable("07:00", "23:00")
        archive_readings(self.database, [reading("2026-01-01 08:00:00")])
        save_settings(self.database, original, AutomaticSessionSettings(False, "06:00", "22:00"))
        archive_readings(self.database, [reading("2026-01-01 08:01:00")])
        sessions, readings = load_session_workspace(self.database)
        self.assertEqual(sessions[0].timing, "Within preferred window")
        self.assertIsNone(next(r for r in readings if r.timestamp.endswith("08:01:00")).session_id)
        with self.assertRaisesRegex(ValueError, "changed"):
            save_settings(self.database, original, original)

    def test_schedule_change_joins_existing_burst_without_reclassifying(self):
        original = self.enable("07:00", "23:00")
        archive_readings(self.database, [reading("2026-01-01 08:00:00")])
        save_settings(self.database, original, AutomaticSessionSettings(True, "09:00", "23:00"))
        archive_readings(self.database, [reading("2026-01-01 08:01:00")])
        sessions, _ = load_session_workspace(self.database)
        self.assertEqual(len(sessions), 1)
        self.assertEqual((sessions[0].period, sessions[0].reading_count), ("morning", 2))

    def test_manual_entries_are_not_assigned_automatically(self):
        self.enable("07:00", "23:00")
        save_manual_measurements(self.database, [ManualMeasurement(datetime(2026, 1, 1, 8), 120, 80, 70)])
        self.assertEqual(load_session_workspace(self.database)[0], ())

    def test_boundary_and_ambiguous_bridge_require_review(self):
        self.enable("07:00", "23:00")
        archive_readings(self.database, [
            reading("2026-01-01 08:00:00"), reading("2026-01-01 08:40:00"),
            reading("2026-01-01 12:59:59"), reading("2026-01-01 13:30:00"),
        ])
        archive_readings(self.database, [reading("2026-01-01 08:20:00")])
        sessions, readings = load_session_workspace(self.database)
        self.assertIsNone(next(r for r in readings if r.timestamp.endswith("08:20:00")).session_id)
        self.assertEqual(next(s.period for s in sessions if s.reading_count and
                              any(r.session_id == s.session_id and r.timestamp.endswith("12:59:59") for r in readings)),
                         "morning")
        self.assertEqual(next(s.period for s in sessions if s.reading_count and
                              any(r.session_id == s.session_id and r.timestamp.endswith("13:30:00") for r in readings)),
                         "evening")

    def test_wake_boundary_separates_close_readings(self):
        self.enable("07:00", "23:00")
        archive_readings(self.database, [reading("2026-01-02 06:59:00"), reading("2026-01-02 07:01:00")])
        sessions, _ = load_session_workspace(self.database)
        self.assertEqual({(s.session_date, s.period) for s in sessions}, {
            ("2026-01-01", "evening"), ("2026-01-02", "morning"),
        })

    def test_timing_boundaries(self):
        start = datetime(2026, 1, 1, 18)
        self.assertEqual(timing_guidance(start, "morning", "18:00", "10:00"), "Outside preferred window")
        self.assertEqual(timing_guidance(start.replace(minute=30), "morning", "18:00", "10:00"), "Within preferred window")
        evening = datetime(2026, 1, 2, 8)
        self.assertEqual(timing_guidance(evening, "evening", "18:00", "10:00", start), "Within preferred window")
        self.assertEqual(timing_guidance(evening, "evening", "18:00", "10:00"), "Morning spacing unknown")
        self.assertEqual(timing_guidance(datetime(2026, 1, 2, 0), "evening", "18:00", "10:00", start),
                         "Outside preferred window")
        self.assertEqual(timing_guidance(datetime(2026, 1, 1, 23, 59, 59), "evening", "18:00", "10:00", start),
                         "Outside preferred window; less than 6 hours after morning")

    def test_overnight_assessment_uses_tracking_day(self):
        self.enable()
        archive_readings(self.database, [
            reading("2026-01-01 18:30:00"), reading("2026-01-02 08:00:00"),
            reading("2026-01-02 18:30:00"), reading("2026-01-03 08:00:00"),
        ])
        candidates = load_assessment_readings(self.database, date(2026, 1, 1), date(2026, 1, 2))
        assessment = build_assessment(date(2026, 1, 1), date(2026, 1, 2), candidates,
                                      [item.timestamp for item in candidates])
        self.assertEqual(len(assessment.included), 2)
        self.assertEqual(assessment.disposition(candidates[1]), "Excluded: day 1")
        self.assertEqual(assessment.disposition(candidates[3]), "Included")

    def test_out_of_day_manual_assignment_remains_visible_on_its_calendar_date(self):
        archive_readings(self.database, [reading("2026-01-03 15:00:00")])
        self.enable()
        archive_readings(self.database, [reading("2026-01-01 18:30:00")])
        session = load_session_workspace(self.database)[0][0]
        assign_readings(self.database, session.session_id, ["2026-01-03 15:00:00"])
        candidates = load_assessment_readings(self.database, date(2026, 1, 3), date(2026, 1, 3))
        self.assertEqual(len(candidates), 1)
        self.assertFalse(candidates[0].automatic)
        self.assertEqual(candidates[0].assessment_day, date(2026, 1, 3))

    def test_migration_creates_restorable_pre_upgrade_backup(self):
        archive_readings(self.database, [reading("2026-01-01 08:00:00")])
        session = create_session(self.database, "2026-01-01", "morning")
        assign_readings(self.database, session, ["2026-01-01 08:00:00"])
        with closing(sqlite3.connect(self.database)) as connection:
            with connection:
                connection.execute("DROP TABLE automatic_sessions")
                connection.execute("DROP TABLE automatic_session_settings")
                connection.execute("PRAGMA user_version = 11")
        initialize_database(self.database)
        validate_current_database(self.database)
        backups = list(self.database.parent.glob("readings.pre-auto-sessions-*.sqlite3"))
        self.assertEqual(len(backups), 1)
        restored = self.database.parent / "restored.sqlite3"
        shutil.copyfile(backups[0], restored)
        with closing(sqlite3.connect(restored)) as connection:
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 11)
            validate_session_schema(connection, 11)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)

    def test_failed_migration_rolls_back_and_backup_survives_relocation(self):
        legacy = self.database.parent / "legacy"
        legacy.mkdir()
        database = legacy / "readings.sqlite3"
        archive_readings(database, [reading("2026-01-01 08:00:00")])
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("DROP TABLE automatic_sessions")
            connection.execute("DROP TABLE automatic_session_settings")
            connection.execute("PRAGMA user_version = 11")
        with patch("bp_app.schema.migrate_v11_to_v12", side_effect=sqlite3.DatabaseError("failed")):
            with self.assertRaisesRegex(sqlite3.DatabaseError, "failed"):
                initialize_database(database)
        with closing(sqlite3.connect(database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 11)
            validate_session_schema(connection, 11)
        initialize_database(database)
        backup = next(legacy.glob("readings.pre-auto-sessions-*.sqlite3"))
        destination = prepare_database_path(self.database.parent, legacy)
        self.assertEqual((destination.parent / backup.name).read_bytes(), backup.read_bytes())


if __name__ == "__main__":
    unittest.main()
