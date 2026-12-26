import gc
import sqlite3
import tempfile
import tkinter as tk
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from bp_app.csv_import import parse_import_rows, preview_import, read_import_file, save_import
from bp_app.display import ReadingDisplay
from bp_app.notes import load_note
from bp_app.paths import prepare_database_path
from bp_app.schema import SCHEMA_VERSION, connect_database, initialize_database
from bp_app.storage import archive_readings, load_archive, reading_source


MAPPING = {
    "date": "datetime", "systolic": "sys", "diastolic": "dia", "pulse": "bpm",
    "movement": "mov", "heartbeat": "ihb", "note": "notes",
}


class CSVImportTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name)
        self.database = self.path / "readings.sqlite3"

    def write_csv(self, text):
        path = self.path / "measurements.csv"
        path.write_text(text, encoding="utf-8-sig", newline="")
        return path

    def test_preview_and_atomic_save_skip_conflicts_and_preserve_flags_and_notes(self):
        archive_readings(self.database, [("2026-01-01 08:00:00", 120, 80, 70, 0, 1)])
        path = self.write_csv(
            "datetime,sys,dia,bpm,mov,ihb,notes\n"
            "2026-01-01 08:00,120,80,70,,, \n"
            "2026-01-01 08:00,121,80,70,,,\n"
            '2026-01-01 09:00,130,85,75,,1," after, exercise "\n'
            '2026-01-01 09:00,130,85,75,,1," after, exercise "\n'
            "2026-01-01 09:00,140,85,75,,1,\n"
            "2026-01-02 10:00,135,86,76,,,\n"
        )
        rows = parse_import_rows(read_import_file(path), MAPPING, "YYYY-MM-DD")
        preview = preview_import(self.database, rows)
        self.assertEqual([item.status for item in preview],
                         ["Duplicate", "Conflict", "New", "Duplicate", "Conflict", "New"])
        self.assertEqual(len(load_archive(self.database)), 1)
        saved = save_import(self.database, rows)
        self.assertEqual([item.status for item in saved], [item.status for item in preview])
        self.assertEqual(load_archive(self.database), [
            ("2026-01-01 08:00:00", 120, 80, 70, 0, 1),
            ("2026-01-01 09:00:00", 130, 85, 75, "", 1),
            ("2026-01-02 10:00:00", 135, 86, 76, "", ""),
        ])
        self.assertEqual(load_note(self.database, "2026-01-01 09:00:00").text, " after, exercise ")
        self.assertEqual(reading_source(self.database, "2026-01-01 09:00:00"), "csv")
        self.assertEqual(reading_source(self.database, "2026-01-01 08:00:00"), "device")
        self.assertEqual([item.status for item in preview_import(self.database, rows)],
                         ["Duplicate", "Conflict", "Duplicate", "Duplicate", "Conflict", "Duplicate"])

    def test_preview_rechecks_concurrent_changes_before_import(self):
        path = self.write_csv("datetime,sys,dia,bpm\n2026-01-01 09:00,130,85,75\n")
        mapping = {key: MAPPING[key] for key in ("date", "systolic", "diastolic", "pulse")}
        rows = parse_import_rows(read_import_file(path), mapping, "YYYY-MM-DD")
        self.assertEqual(preview_import(self.database, rows)[0].status, "New")
        self.assertFalse(self.database.exists())
        archive_readings(self.database, [("2026-01-01 09:00:00", 140, 90, 80, 0, 0)])
        self.assertEqual(save_import(self.database, rows)[0].status, "Conflict")
        self.assertEqual(load_archive(self.database)[0][1:4], (140, 90, 80))

    def test_database_failure_rolls_back_the_whole_import(self):
        path = self.write_csv(
            "datetime,sys,dia,bpm\n2026-01-01 09:00,130,85,75\n2026-01-01 10:00,140,90,80\n"
        )
        mapping = {key: MAPPING[key] for key in ("date", "systolic", "diastolic", "pulse")}
        rows = parse_import_rows(read_import_file(path), mapping, "YYYY-MM-DD")
        initialize_database(self.database)
        with closing(connect_database(self.database)) as connection, connection:
            connection.execute(
                """CREATE TRIGGER reject_second_import BEFORE INSERT ON readings
                   WHEN NEW.sys = 140 BEGIN SELECT RAISE(ABORT, 'test failure'); END"""
            )
        with self.assertRaisesRegex(sqlite3.DatabaseError, "test failure"):
            save_import(self.database, rows)
        self.assertEqual(load_archive(self.database), [])
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM imported_readings").fetchone()[0], 0)

    def test_rejects_bad_rows_mapping_and_ambiguous_format_before_writing(self):
        path = self.write_csv(
            "Date,Time,Upper,Lower,Heart\n"
            "03/04/2026,09:15 PM,120,80,65\n"
            "04/04/2026,10:00,invalid,80,65\n"
        )
        source = read_import_file(path)
        mapping = {"date": "Date", "time": "Time", "systolic": "Upper", "diastolic": "Lower", "pulse": "Heart"}
        with self.assertRaisesRegex(ValueError, "CSV line 3"):
            parse_import_rows(source, mapping, "DD/MM/YYYY")
        with self.assertRaisesRegex(ValueError, "date format"):
            parse_import_rows(source, mapping, "")
        with self.assertRaisesRegex(ValueError, "different valid"):
            parse_import_rows(source, {**mapping, "pulse": "Upper"}, "DD/MM/YYYY")
        source = read_import_file(self.write_csv(
            "Date,Time,Upper,Lower,Heart\n03/04/2026,09:15 PM,120,80,65\n"
        ))
        uk = parse_import_rows(source, mapping, "DD/MM/YYYY")[0]
        us = parse_import_rows(source, mapping, "MM/DD/YYYY")[0]
        self.assertEqual(uk.reading.measurement.timestamp.isoformat(), "2026-04-03T21:15:00")
        self.assertEqual(us.reading.measurement.timestamp.isoformat(), "2026-03-04T21:15:00")
        self.assertFalse(self.database.exists())
        with self.assertRaisesRegex(ValueError, "unique"):
            read_import_file(self.write_csv("sys,SYS\n120,130\n"))
        with self.assertRaisesRegex(ValueError, "expected 2 columns"):
            read_import_file(self.write_csv("date,sys\n2026-01-01,120,extra\n"))

    def test_v10_migration_backups_and_rolls_back_on_failure(self):
        archive_readings(self.database, [("2026-01-01 08:00:00", 120, 80, 70, 0, 1)])
        with closing(connect_database(self.database)) as connection, connection:
            connection.execute("DROP TABLE automatic_sessions")
            connection.execute("DROP TABLE automatic_session_settings")
            connection.execute("DROP TABLE imported_readings")
            connection.execute("PRAGMA user_version = 10")
        with patch("bp_app.schema.migrate_v10_to_v11", side_effect=sqlite3.DatabaseError("failed")):
            with self.assertRaisesRegex(sqlite3.DatabaseError, "failed"):
                initialize_database(self.database)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 10)
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_master WHERE name='imported_readings'"
            ).fetchone())
        initialize_database(self.database)
        backup = next(self.path.glob("readings.pre-csv-import-*.sqlite3"))
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 10)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 1)
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_csv_import_backup_is_preserved_during_database_relocation(self):
        legacy = self.path / "legacy"
        legacy.mkdir()
        database = legacy / "readings.sqlite3"
        initialize_database(database)
        with closing(connect_database(database)) as connection, connection:
            connection.execute("DROP TABLE automatic_sessions")
            connection.execute("DROP TABLE automatic_session_settings")
            connection.execute("DROP TABLE imported_readings")
            connection.execute("PRAGMA user_version = 10")
        initialize_database(database)
        backup = next(legacy.glob("readings.pre-csv-import-*.sqlite3"))
        destination = prepare_database_path(self.path, legacy)
        self.assertTrue((destination.parent / backup.name).is_file())
        with closing(sqlite3.connect(destination.parent / backup.name)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 10)


class CSVImportViewTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name)
        self.database = self.path / "readings.sqlite3"
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.app = ReadingDisplay(self.root, self.path, self.path, self.database)

    def test_choose_map_preview_and_confirm_import_refreshes_history(self):
        path = self.path / "custom.csv"
        path.write_text("Date,Time,Upper,Lower,Heart\n03/04/2026,09:15,120,80,65\n", encoding="utf-8")
        self.assertTrue(self.app.dashboard.import_csv_button.instate(["!disabled"]))
        self.app.dashboard.import_csv_button.invoke()
        dialog = self.app.csv_import_dialog
        self.app.open_csv_import()
        self.assertIs(self.app.csv_import_dialog, dialog)
        with patch("bp_app.csv_import_view.filedialog.askopenfilename", return_value=str(path)):
            dialog.choose_button.invoke()
        for field, column in (("systolic", "Upper"), ("diastolic", "Lower"), ("pulse", "Heart")):
            dialog.mapping[field].set(column)
        dialog.date_format.set("DD/MM/YYYY")
        dialog.preview_button.invoke()
        self.assertEqual(len(dialog.preview_table.get_children()), 1)
        self.assertTrue(dialog.import_button.instate(["!disabled"]))
        self.assertIn("1 new", dialog.status.get())
        dialog.date_format.set("MM/DD/YYYY")
        self.assertTrue(dialog.import_button.instate(["disabled"]))
        dialog.date_format.set("DD/MM/YYYY")
        dialog.preview_button.invoke()
        with patch("bp_app.csv_import_view.messagebox.askyesno", return_value=False):
            dialog.import_button.invoke()
        self.assertFalse(self.database.exists())
        with patch("bp_app.csv_import_view.messagebox.askyesno", return_value=True), \
                patch("bp_app.csv_import_view.messagebox.showinfo"):
            dialog.import_button.invoke()
        self.assertFalse(dialog.winfo_exists())
        self.assertEqual(load_archive(self.database), [("2026-04-03 09:15:00", 120, 80, 65, "", "")])
        self.assertEqual(len(self.app.table.get_children()), 1)
        self.app.table.selection_set(self.app.table.get_children()[0])
        self.app.show_selected_reading(None)
        self.assertIn("CSV import", self.app.selected_details.get())
        self.assertIn("Not recorded", self.app.selected_details.get())

    def test_device_zero_flags_remain_recorded(self):
        archive_readings(self.database, [("2026-01-01 09:00:00", 120, 80, 65, 0, 0)])
        self.app.refresh_history()
        self.app.table.selection_set(self.app.table.get_children()[0])
        self.app.show_selected_reading(None)
        self.assertIn("Movement flag: 0", self.app.selected_details.get())
        self.assertIn("Irregular heartbeat flag: 0", self.app.selected_details.get())

    def test_inconsistent_pressure_is_identified_before_csv_import(self):
        path = self.path / "inconsistent.csv"
        path.write_text("date,sys,dia,bpm\n01/01/2026 09:00,80,100,65\n", encoding="utf-8")
        self.app.open_csv_import()
        dialog = self.app.csv_import_dialog
        with patch("bp_app.csv_import_view.filedialog.askopenfilename", return_value=str(path)):
            dialog.choose_file()
        dialog.date_format.set("DD/MM/YYYY")
        dialog.preview()
        self.assertIn("CSV line(s): 2", dialog.status.get())
        with patch("bp_app.csv_import_view.messagebox.askyesno", return_value=False) as confirm:
            dialog.import_rows()
        self.assertIn("Systolic is not greater", confirm.call_args.args[1])
        self.assertFalse(self.database.exists())
        with (
            patch("bp_app.csv_import_view.messagebox.askyesno", return_value=True),
            patch("bp_app.csv_import_view.messagebox.showinfo"),
        ):
            dialog.import_rows()
        self.assertEqual(load_archive(self.database)[0][1:4], (80, 100, 65))

    def test_warning_covers_duplicate_that_becomes_new_before_import(self):
        archive_readings(self.database, [("2026-01-01 09:00:00", 80, 100, 65, 0, 0)])
        path = self.path / "reclassified.csv"
        path.write_text(
            "date,sys,dia,bpm\n01/01/2026 09:00,80,100,65\n01/01/2026 09:01,120,80,65\n",
            encoding="utf-8",
        )
        self.app.open_csv_import()
        dialog = self.app.csv_import_dialog
        with patch("bp_app.csv_import_view.filedialog.askopenfilename", return_value=str(path)):
            dialog.choose_file()
        dialog.date_format.set("DD/MM/YYYY")
        dialog.preview()
        self.assertIn("CSV line(s): 2", dialog.status.get())
        with closing(connect_database(self.database)) as connection, connection:
            connection.execute("DELETE FROM readings WHERE datetime = ?", ("2026-01-01 09:00:00",))
        with (
            patch("bp_app.csv_import_view.messagebox.askyesno", return_value=True) as confirm,
            patch("bp_app.csv_import_view.messagebox.showinfo"),
        ):
            dialog.import_rows()
        self.assertIn("CSV line(s): 2", confirm.call_args.args[1])
        self.assertEqual([row[1:4] for row in load_archive(self.database)], [(80, 100, 65), (120, 80, 65)])


if __name__ == "__main__":
    unittest.main()
