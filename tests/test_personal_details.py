import gc
import sqlite3
import tempfile
import tkinter as tk
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from bp_app.display import ReadingDisplay
from bp_app.paths import prepare_database_path
from bp_app.personal_details import (
    PersonalDetailsConflictError, load_personal_details, parse_personal_details, save_personal_details,
)
from bp_app.schema import (
    SCHEMA_VERSION, connect_database, initialize_database, migrate_v3_to_v4, migrate_v4_to_v5, migrate_v5_to_v6,
)
from tests.test_targets import create_v3_database


FIELDS = (
    "Example Patient", "29/02/2000", "1 Example Street", "Flat 2", "Exampletown", "Example County",
    "AA1 1AA", "01234 567890", "example@example.test", "1234567890", "other-reference",
)


class PersonalDetailsTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.directory = Path(self.folder.name)
        self.database = self.directory / "readings.sqlite3"

    def create_v5_database(self):
        create_v3_database(self.database)
        with closing(connect_database(self.database)) as connection:
            with connection:
                migrate_v3_to_v4(connection)
                migrate_v4_to_v5(connection)
                connection.execute(
                    """INSERT INTO personal_targets
                       (id, systolic_lower, systolic_upper, diastolic_lower, diastolic_upper, revision)
                       VALUES (1, 100, 140, 60, 90, ?)""", ("a" * 32,),
                )
                connection.execute("PRAGMA user_version = 5")

    def test_save_reload_edit_and_optimistic_conflict(self):
        initial = load_personal_details(self.database)
        self.assertIsNone(initial.details)
        self.assertFalse(self.database.exists())
        details = parse_personal_details(FIELDS)
        self.assertEqual(details.date_of_birth, "2000-02-29")
        self.assertEqual(details.display_values(), FIELDS)
        first = save_personal_details(self.database, initial, details)
        self.assertEqual(load_personal_details(self.database), first)
        changed = save_personal_details(self.database, first, replace(details, telephone="09999 123456"))
        with self.assertRaises(PersonalDetailsConflictError):
            save_personal_details(self.database, first, details)
        with self.assertRaises(PersonalDetailsConflictError):
            save_personal_details(self.database, initial, details)
        self.assertEqual(load_personal_details(self.database), changed)

    def test_required_fields_dates_and_optional_fields(self):
        for index in (0, 1, 2, 4, 6, 7):
            values = list(FIELDS)
            values[index] = "   "
            with self.subTest(required=index), self.assertRaises(ValueError):
                parse_personal_details(values)
        for birth in ("29/02/2001", "1/01/2000", "2000-02-29", (date.today() + timedelta(days=1)).strftime("%d/%m/%Y")):
            values = list(FIELDS)
            values[1] = birth
            with self.subTest(birth=birth), self.assertRaises(ValueError):
                parse_personal_details(values)
        values = list(FIELDS)
        for index in (3, 5, 8, 9, 10):
            values[index] = ""
        self.assertEqual(parse_personal_details(values).display_values(), tuple(values))
        values[0] = "Invalid\nName"
        with self.assertRaises(ValueError):
            parse_personal_details(values)
        self.assertFalse(self.database.exists())

    def test_simultaneous_initial_saves_do_not_overwrite(self):
        initialize_database(self.database)
        snapshot = load_personal_details(self.database)
        details = parse_personal_details(FIELDS)

        def save(name):
            try:
                save_personal_details(self.database, snapshot, replace(details, name=name))
                return "saved"
            except PersonalDetailsConflictError:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertCountEqual(list(executor.map(save, ("First", "Second"))), ("saved", "conflict"))

    def test_version_five_backup_and_migration_preserve_existing_data(self):
        self.create_v5_database()
        initialize_database(self.database)
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM measurement_notes").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT systolic_lower FROM personal_targets").fetchone()[0], 100)
        backup = next(self.directory.glob("readings.pre-personal-details-*.sqlite3"))
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 5)
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_master WHERE name='personal_details'"
            ).fetchone())
        self.assertIsNone(load_personal_details(self.database).details)

    def test_backup_or_migration_failure_leaves_version_five_unchanged(self):
        for failure in ("backup", "migration"):
            with self.subTest(failure=failure):
                self.database = self.directory / f"{failure}.sqlite3"
                self.create_v5_database()
                if failure == "backup":
                    target = "bp_app.schema.backup_v5_database"
                    action = OSError("backup failed")
                    error_type = OSError
                else:
                    target = "bp_app.schema.migrate_v5_to_v6"

                    def action(connection):
                        migrate_v5_to_v6(connection)
                        raise sqlite3.OperationalError("migration failed")

                    error_type = sqlite3.OperationalError
                with patch(target, side_effect=action), self.assertRaises(error_type):
                    initialize_database(self.database)
                with closing(sqlite3.connect(self.database)) as connection:
                    self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 5)
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
                    self.assertIsNone(connection.execute(
                        "SELECT name FROM sqlite_master WHERE name='personal_details'"
                    ).fetchone())

    def test_personal_details_backup_moves_with_legacy_database(self):
        legacy = self.directory / "old"
        legacy.mkdir()
        self.database = legacy / "readings.sqlite3"
        self.create_v5_database()
        initialize_database(self.database)
        backup = next(legacy.glob("readings.pre-personal-details-*.sqlite3"))
        destination = prepare_database_path(self.directory, legacy)
        self.assertEqual((destination.parent / backup.name).read_bytes(), backup.read_bytes())

    def test_settings_save_reopen_conflict_and_unsaved_navigation(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = ReadingDisplay(root, self.directory, self.directory, self.database)
        app.tabs.select(app.settings)
        root.update()
        editor = app.settings.personal_details
        self.assertTrue(all(not entry.instate(["disabled"]) for entry in editor.entries))
        for variable, value in zip(editor.values, FIELDS):
            variable.set(value)
        editor.save_button.invoke()
        self.assertEqual(load_personal_details(self.database).details.display_values(), FIELDS)
        app.tabs.select(app.history_tab)
        root.update()
        app.tabs.select(app.settings)
        root.update()
        self.assertEqual(tuple(variable.get() for variable in editor.values), FIELDS)

        editor.values[0].set("Unsaved Name")
        with patch("bp_app.personal_details_view.messagebox.askyesnocancel", return_value=None):
            app.tabs.select(app.history_tab)
            root.update()
            self.assertEqual(app.tabs.select(), str(app.settings))
            app.close()
            self.assertTrue(root.winfo_exists())
        saved = load_personal_details(self.database)
        save_personal_details(self.database, saved, replace(saved.details, name="Changed Elsewhere"))
        with patch("bp_app.personal_details_view.messagebox.showerror") as error:
            editor.save_button.invoke()
        error.assert_called_once()
        self.assertEqual(editor.values[0].get(), "Unsaved Name")
        editor.cancel_button.invoke()
        self.assertEqual(editor.values[0].get(), "Changed Elsewhere")
        self.assertFalse(editor.is_dirty())

    def test_failed_load_disables_personal_details_until_retry(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = ReadingDisplay(root, self.directory, self.directory, self.database)
        with (
            patch("bp_app.personal_details_view.load_personal_details", side_effect=sqlite3.DatabaseError("unavailable")),
            patch("bp_app.personal_details_view.messagebox.showerror") as error,
        ):
            app.tabs.select(app.settings)
            root.update()
        error.assert_called_once()
        editor = app.settings.personal_details
        self.assertTrue(all(entry.instate(["disabled"]) for entry in editor.entries))
        editor.reload_button.invoke()
        self.assertTrue(all(not entry.instate(["disabled"]) for entry in editor.entries))

    def test_validation_and_navigation_save_or_discard(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = ReadingDisplay(root, self.directory, self.directory, self.database)
        app.tabs.select(app.settings)
        root.update()
        editor = app.settings.personal_details
        for variable, value in zip(editor.values, FIELDS):
            variable.set(value)
        editor.values[1].set("invalid")
        with patch("bp_app.personal_details_view.messagebox.showerror") as error:
            editor.save_button.invoke()
        error.assert_called_once()
        self.assertFalse(self.database.exists())
        self.assertEqual(editor.values[1].get(), "invalid")
        editor.values[1].set(FIELDS[1])
        with patch("bp_app.personal_details_view.messagebox.askyesnocancel", return_value=True):
            app.tabs.select(app.history_tab)
            root.update()
        self.assertEqual(load_personal_details(self.database).details.display_values(), FIELDS)
        app.tabs.select(app.settings)
        root.update()
        editor.values[0].set("Discarded")
        with patch("bp_app.personal_details_view.messagebox.askyesnocancel", return_value=False):
            app.tabs.select(app.history_tab)
            root.update()
        self.assertEqual(load_personal_details(self.database).details.name, FIELDS[0])
        self.assertEqual(editor.values[0].get(), FIELDS[0])
