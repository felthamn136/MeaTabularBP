import gc
import sqlite3
import tempfile
import tkinter as tk
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from bp_app.display import ReadingDisplay, parse_custom_date
from bp_app.manual_entry import (
    ManualEntryConflictError, ManualMeasurement, parse_manual_measurement, save_manual_measurements,
)
from bp_app.schema import SCHEMA_VERSION, connect_database, initialize_database, migrate_v9_to_v10
from bp_app.storage import archive_readings, load_archive


FIRST = ManualMeasurement(datetime(2026, 1, 1, 8, 30, 0), 120, 80, 65)
SECOND = ManualMeasurement(datetime(2026, 1, 1, 8, 35, 10), 123, 81, 66)


class ManualEntryTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "readings.sqlite3"

    def test_validates_dates_times_and_positive_integer_measurements(self):
        self.assertEqual(
            parse_manual_measurement(("01/01/2026", "08:30", "120", "80", "65"), parse_custom_date), FIRST,
        )
        self.assertEqual(
            parse_manual_measurement(("01/01/2026", "08:35:10", "123", "81", "66"), parse_custom_date), SECOND,
        )
        for values in (
            ("31/02/2026", "08:30", "120", "80", "65"),
            ("01/01/2026", "24:00", "120", "80", "65"),
            ("01/01/2026", "", "120", "80", "65"),
            ("01/01/2026", "08:30", "0", "80", "65"),
            ("01/01/2026", "08:30", "120", "-1", "65"),
            ("01/01/2026", "08:30", "120", "80", "1.5"),
            ("01/01/2026", "08:30", "9223372036854775808", "80", "65"),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                parse_manual_measurement(values, parse_custom_date)
        self.assertFalse(self.database.exists())

    def test_saves_one_row_per_measurement_and_keeps_flags_unknown(self):
        save_manual_measurements(self.database, (FIRST, SECOND))
        self.assertEqual(load_archive(self.database), [
            ("2026-01-01 08:30:00", 120, 80, 65, "", ""),
            ("2026-01-01 08:35:10", 123, 81, 66, "", ""),
        ])
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM manual_readings").fetchone()[0], 2)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_conflicts_and_invalid_batch_never_partially_save(self):
        archive_readings(self.database, [("2026-01-01 08:35:10", "150", "90", "70", "0", "1")])
        for measurements in ((FIRST, SECOND), (FIRST, FIRST), (FIRST, replace(SECOND, pulse=0))):
            with self.subTest(measurements=measurements), self.assertRaises(ValueError):
                save_manual_measurements(self.database, measurements)
            self.assertEqual(load_archive(self.database), [("2026-01-01 08:35:10", 150, 90, 70, 0, 1)])
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM manual_readings").fetchone()[0], 0)

    def test_concurrent_same_timestamp_has_one_winner(self):
        initialize_database(self.database)

        def insert(measurement):
            try:
                save_manual_measurements(self.database, (measurement,))
                return "saved"
            except ManualEntryConflictError:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(insert, (FIRST, replace(FIRST, systolic=140))))
        self.assertCountEqual(outcomes, ("saved", "conflict"))
        self.assertEqual(len(load_archive(self.database)), 1)

    def create_v9_database(self):
        archive_readings(self.database, [("2026-01-01 08:00:00", "130", "80", "70", "0", "1")])
        with closing(connect_database(self.database)) as connection:
            with connection:
                connection.execute("DROP TABLE automatic_sessions")
                connection.execute("DROP TABLE automatic_session_settings")
                connection.execute("DROP TABLE imported_readings")
                connection.execute("DROP TABLE manual_readings")
                connection.execute("PRAGMA user_version = 9")

    def test_v9_migration_backs_up_and_preserves_readings(self):
        self.create_v9_database()
        initialize_database(self.database)
        backup = next(Path(self.folder.name).glob("readings.pre-manual-readings-*.sqlite3"))
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 9)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 1)
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_master WHERE name='manual_readings'"
            ).fetchone())
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(load_archive(self.database), [("2026-01-01 08:00:00", 130, 80, 70, 0, 1)])

    def test_failed_migration_rolls_back(self):
        self.create_v9_database()

        def fail(connection):
            migrate_v9_to_v10(connection)
            raise sqlite3.DatabaseError("migration failed")

        with patch("bp_app.schema.migrate_v9_to_v10", side_effect=fail), self.assertRaises(sqlite3.DatabaseError):
            initialize_database(self.database)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 9)
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_master WHERE name='manual_readings'"
            ).fetchone())
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 1)


class ManualEntryViewTests(unittest.TestCase):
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

    @staticmethod
    def fill(row, values):
        for variable, value in zip(row.values, values):
            variable.set(value)

    def test_edit_multiple_rows_save_and_display_manual_flags(self):
        self.app.dashboard.manual_entry_button.invoke()
        dialog = self.app.manual_entry_dialog
        self.app.open_manual_entry()
        self.assertIs(self.app.manual_entry_dialog, dialog)
        self.fill(dialog.rows[0], ("01/01/2026", "08:30", "120", "80", "65"))
        dialog.add_button.invoke()
        self.fill(dialog.rows[1], ("01/01/2026", "08:35:10", "123", "81", "66"))
        dialog.rows[0].values[2].set("125")
        with patch("bp_app.manual_entry_view.messagebox.showinfo") as success:
            dialog.save_button.invoke()
        success.assert_called_once()
        self.assertFalse(dialog.winfo_exists())
        self.assertEqual([row[1:] for row in load_archive(self.database)], [
            (125, 80, 65, "", ""), (123, 81, 66, "", ""),
        ])
        self.assertEqual(len(self.app.table.get_children()), 2)
        self.app.table.selection_set(self.app.table.get_children()[0])
        self.app.show_selected_reading(None)
        self.assertIn("Manually entered", self.app.selected_details.get())
        self.assertIn("not recorded", self.app.selected_details.get())

    def test_inconsistent_pressure_requires_confirmation_without_changing_values(self):
        self.app.open_manual_entry()
        dialog = self.app.manual_entry_dialog
        self.fill(dialog.rows[0], ("01/01/2026", "08:30", "80", "100", "65"))
        with patch("bp_app.manual_entry_view.messagebox.askyesno", return_value=False) as confirm:
            dialog.save()
        self.assertIn("Systolic is not greater", confirm.call_args.args[1])
        self.assertFalse(self.database.exists())
        self.assertTrue(dialog.winfo_exists())
        with (
            patch("bp_app.manual_entry_view.messagebox.askyesno", return_value=True),
            patch("bp_app.manual_entry_view.messagebox.showinfo"),
        ):
            dialog.save()
        self.assertEqual(load_archive(self.database)[0][1:4], (80, 100, 65))
        self.app.table.selection_set(self.app.table.get_children()[0])
        self.app.show_selected_reading(None)
        self.assertIn("Check values", self.app.selected_details.get())
        self.assertIn("not a diagnosis", self.app.selected_details.get())

    def test_invalid_and_duplicate_batches_preserve_entries_for_editing(self):
        self.app.open_manual_entry()
        dialog = self.app.manual_entry_dialog
        self.fill(dialog.rows[0], ("01/01/2026", "08:30", "120", "80", "65"))
        dialog.add_row()
        self.fill(dialog.rows[1], ("01/01/2026", "08:35", "", "81", "66"))
        with patch("bp_app.manual_entry_view.messagebox.showerror") as error:
            dialog.save()
        self.assertIn("Entry 2", error.call_args.args[1])
        self.assertFalse(self.database.exists())
        self.fill(dialog.rows[1], ("01/01/2026", "08:30", "123", "81", "66"))
        with patch("bp_app.manual_entry_view.messagebox.showerror") as error:
            dialog.save()
        self.assertIn("No entries were saved", error.call_args.args[1])
        self.assertFalse(self.database.exists())
        self.assertTrue(dialog.winfo_exists())
        with patch("bp_app.manual_entry_view.messagebox.askyesno", return_value=False):
            self.assertFalse(dialog.close())
        with patch("bp_app.manual_entry_view.messagebox.askyesno", return_value=True):
            self.assertTrue(dialog.close())

    def test_preserves_unsaved_note_until_deferred_refresh(self):
        archive_readings(self.database, [("2026-01-01 08:00:00", "130", "80", "70", "0", "1")])
        self.app.refresh_history()
        self.app.table.selection_set(self.app.table.get_children()[0])
        self.app.show_selected_reading(None)
        self.app.note_entry.insert("1.0", "Unsaved note")
        self.app.open_manual_entry()
        dialog = self.app.manual_entry_dialog
        self.fill(dialog.rows[0], ("01/01/2026", "08:30", "120", "80", "65"))
        with patch("bp_app.manual_entry_view.messagebox.showinfo"):
            dialog.save()
        self.assertEqual(self.app.note_entry.get("1.0", "end-1c"), "Unsaved note")
        self.assertTrue(self.app.transfer_refresh_deferred)
        self.assertEqual(len(self.app.table.get_children()), 1)
        self.app.cancel_note_changes()
        self.root.update()
        self.assertEqual(len(self.app.table.get_children()), 2)

    def test_calendar_restores_manual_entry_grab(self):
        self.app.open_manual_entry()
        dialog = self.app.manual_entry_dialog
        self.assertEqual(str(dialog.rows[0].widgets[1].cget("compound")), "image")
        self.assertEqual(len(dialog.rows[0].widgets[1].cget("image")), 3)
        dialog.rows[0].values[0].set("01/02/2024")
        dialog.rows[0].widgets[1].invoke()
        picker = next(child for child in dialog.winfo_children() if isinstance(child, tk.Toplevel))
        self.assertIs(self.root.grab_current(), picker)
        widgets = [picker]
        for widget in widgets:
            widgets.extend(widget.winfo_children())
        next(widget for widget in widgets if widget.winfo_class() == "TButton" and widget.cget("text") == "29").invoke()
        self.assertEqual(dialog.rows[0].values[0].get(), "29/02/2024")
        self.assertIs(self.root.grab_current(), dialog)


if __name__ == "__main__":
    unittest.main()
