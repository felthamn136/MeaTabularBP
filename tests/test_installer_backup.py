import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from bp_app.paths import verify_database
from bp_app.schema import mark_database_required
from bp_app.storage import archive_readings, load_archive
from tools.installer_backup import backup_before_install, main


class InstallerBackupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.data_root = self.home / "local" / "MeaTabularBP" / "readings"
        self.primary = self.home / "SQLite_UserDate" / "readings.sqlite3"
        self.legacy = self.data_root / "readings.sqlite3"

    def test_clean_install_does_not_create_database(self):
        self.assertIsNone(backup_before_install(self.home, self.data_root))
        self.assertFalse(self.primary.exists())
        self.assertFalse(self.legacy.exists())

    def test_current_database_is_backed_up_without_modification(self):
        self.primary.parent.mkdir(parents=True)
        archive_readings(self.primary, [("2026-01-01 10:00:00", 120, 80, 70, 0, 0)])
        before = load_archive(self.primary)
        backup = backup_before_install(self.home, self.data_root)
        self.assertEqual(backup.parent, self.primary.parent)
        self.assertEqual(load_archive(backup), before)
        self.assertEqual(load_archive(self.primary), before)
        with closing(sqlite3.connect(backup)) as connection:
            verify_database(connection)

    def test_legacy_database_is_backed_up_if_primary_does_not_exist(self):
        self.data_root.mkdir(parents=True)
        with closing(sqlite3.connect(self.legacy)) as connection:
            connection.execute(
                "CREATE TABLE readings (datetime TEXT PRIMARY KEY NOT NULL, "
                "sys INTEGER NOT NULL, dia INTEGER NOT NULL, bpm INTEGER NOT NULL, "
                "mov INTEGER NOT NULL, ihb INTEGER NOT NULL)"
            )
            connection.execute("INSERT INTO readings VALUES ('2026-01-01', 120, 80, 70, 0, 0)")
            connection.commit()
        backup = backup_before_install(self.home, self.data_root)
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("SELECT sys FROM readings").fetchone(), (120,))
        self.assertFalse(self.primary.exists())

    def test_existing_primary_takes_precedence_over_stale_legacy(self):
        self.primary.parent.mkdir(parents=True)
        self.data_root.mkdir(parents=True)
        archive_readings(self.primary, [("2026-01-01 10:00:00", 120, 80, 70, 0, 0)])
        self.legacy.write_bytes(b"stale legacy data")
        backup = backup_before_install(self.home, self.data_root)
        self.assertEqual(load_archive(backup), load_archive(self.primary))
        self.assertEqual(self.legacy.read_bytes(), b"stale legacy data")

    def test_snapshot_includes_uncheckpointed_wal_changes(self):
        self.primary.parent.mkdir(parents=True)
        archive_readings(self.primary, [("2026-01-01 10:00:00", 120, 80, 70, 0, 0)])
        with closing(sqlite3.connect(self.primary)) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA wal_autocheckpoint=0")
            connection.execute(
                "INSERT INTO readings (datetime, sys, dia, bpm, mov, ihb) "
                "VALUES ('2026-01-02 10:00:00', 130, 85, 75, 0, 0)"
            )
            connection.commit()
            self.assertTrue(self.primary.with_name("readings.sqlite3-wal").exists())
            backup = backup_before_install(self.home, self.data_root)
            self.assertEqual(len(load_archive(backup)), 2)

    def test_marked_missing_primary_is_not_replaced_by_legacy(self):
        self.primary.parent.mkdir(parents=True)
        self.data_root.mkdir(parents=True)
        archive_readings(self.primary, [("2026-01-01 10:00:00", 120, 80, 70, 0, 0)])
        mark_database_required(self.primary, self.data_root)
        self.primary.unlink()
        self.legacy.write_bytes(b"old data")
        with self.assertRaises(FileNotFoundError):
            backup_before_install(self.home, self.data_root)
        self.assertEqual(self.legacy.read_bytes(), b"old data")

    def test_secondary_marker_prevents_legacy_fallback(self):
        self.data_root.mkdir(parents=True)
        (self.data_root / ".primary-database-required").write_text("required")
        self.legacy.write_bytes(b"old data")
        with self.assertRaises(FileNotFoundError):
            backup_before_install(self.home, self.data_root)
        self.assertEqual(self.legacy.read_bytes(), b"old data")

    def test_corrupt_database_aborts_without_leaving_backup(self):
        self.primary.parent.mkdir(parents=True)
        self.primary.write_bytes(b"not a database")
        with self.assertRaises(sqlite3.DatabaseError):
            backup_before_install(self.home, self.data_root)
        self.assertEqual(self.primary.read_bytes(), b"not a database")
        self.assertEqual(list(self.primary.parent.glob("*.pre-installer-*.sqlite3")), [])

    def test_backup_failure_is_propagated(self):
        self.primary.parent.mkdir(parents=True)
        self.primary.write_bytes(b"existing")
        with patch("tools.installer_backup.copy_database", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                backup_before_install(self.home, self.data_root)
        self.assertEqual(self.primary.read_bytes(), b"existing")

    def test_command_reports_failure_for_the_installer(self):
        error_file = self.home / "error.txt"
        with (
            patch("sys.argv", ["installer_backup", "--error-file", str(error_file)]),
            patch("tools.installer_backup.Path.home", return_value=self.home),
            patch("tools.installer_backup.backup_before_install", side_effect=OSError("disk full")),
        ):
            self.assertEqual(main(), 1)
        self.assertIn("disk full", error_file.read_text(encoding="utf-8"))

    def test_command_uses_isolated_beta_paths(self):
        error_file = self.home / "error.txt"
        with (
            patch("sys.argv", ["installer_backup", "--error-file", str(error_file)]),
            patch("tools.installer_backup.Path.home", return_value=self.home),
            patch.dict("os.environ", {"LOCALAPPDATA": str(self.home)}),
            patch("tools.installer_backup.backup_before_install") as backup,
        ):
            self.assertEqual(main(), 0)
        backup.assert_called_once_with(
            self.home / "MeaTabula-Beta",
            self.home / "MeaTabularBP-Beta" / "readings",
        )
