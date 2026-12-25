import gc
import sqlite3
import tempfile
import tkinter as tk
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tkinter import font, ttk
from unittest.mock import patch

from bp_app.display import ReadingDisplay
from bp_app.gp_details import GPDetailsConflictError, load_gp_details, parse_gp_details, save_gp_details
from bp_app.paths import prepare_database_path
from bp_app.schema import (
    SCHEMA_VERSION, connect_database, initialize_database, migrate_v3_to_v4, migrate_v4_to_v5,
    migrate_v5_to_v6, migrate_v6_to_v7, migrate_v7_to_v8,
)
from tests.test_targets import create_v3_database


FIELDS = (
    "Dr Example", "Example Practice", "1 Example Street", "Building 2", "Exampletown", "Example County",
    "AA1 1AA", "01234 567890", "practice@example.test",
)


class GPDetailsTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.directory = Path(self.folder.name)
        self.database = self.directory / "readings.sqlite3"

    def create_v6_database(self):
        create_v3_database(self.database)
        with closing(connect_database(self.database)) as connection:
            with connection:
                migrate_v3_to_v4(connection)
                migrate_v4_to_v5(connection)
                migrate_v5_to_v6(connection)
                connection.execute(
                    """INSERT INTO personal_details
                       (id, name, date_of_birth, address_line_1, address_line_2, town_city, county, postcode,
                        telephone, email, chi_number, health_reference, revision)
                       VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    ("Example Patient", "2000-02-29", "Address", "", "Town", "", "AA1 1AA",
                     "0123456", "", "", "", "a" * 32),
                )
                connection.execute("PRAGMA user_version = 6")

    def test_create_edit_clear_and_conflict_preserve_details(self):
        initial = load_gp_details(self.database)
        self.assertIsNone(initial.details)
        self.assertFalse(self.database.exists())
        details = parse_gp_details(FIELDS)
        first = save_gp_details(self.database, initial, details)
        self.assertEqual(load_gp_details(self.database), first)
        changed = save_gp_details(self.database, first, replace(details, telephone="09999 123456"))
        with self.assertRaises(GPDetailsConflictError):
            save_gp_details(self.database, first, details)
        with self.assertRaises(GPDetailsConflictError):
            save_gp_details(self.database, initial, details)
        self.assertEqual(load_gp_details(self.database), changed)
        cleared = save_gp_details(self.database, changed, parse_gp_details(("",) * 9))
        self.assertEqual(load_gp_details(self.database), cleared)
        self.assertEqual(cleared.details.values(), ("",) * 9)

    def test_optional_fields_and_invalid_control_characters(self):
        details = parse_gp_details(("", " Practice ", "", "", "", "", "", "", ""))
        self.assertEqual(details.practice_name, "Practice")
        for values in (("x",) * 8, ("one\npractice", *("",) * 8)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                parse_gp_details(values)
        self.assertFalse(self.database.exists())

    def test_concurrent_initial_saves_cannot_overwrite(self):
        initialize_database(self.database)
        snapshot = load_gp_details(self.database)
        details = parse_gp_details(FIELDS)

        def save(name):
            try:
                save_gp_details(self.database, snapshot, replace(details, practice_name=name))
                return "saved"
            except GPDetailsConflictError:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertCountEqual(list(executor.map(save, ("First", "Second"))), ("saved", "conflict"))

    def test_migration_backs_up_and_preserves_patient_data(self):
        self.create_v6_database()
        initialize_database(self.database)
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM session_readings").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT name FROM personal_details").fetchone()[0], "Example Patient")
        backup = next(self.directory.glob("readings.pre-gp-details-*.sqlite3"))
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 6)
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("SELECT name FROM personal_details").fetchone()[0], "Example Patient")
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_master WHERE name='gp_details'"
            ).fetchone())
        self.assertIsNone(load_gp_details(self.database).details)

    def create_v7_database(self):
        self.create_v6_database()
        with closing(connect_database(self.database)) as connection:
            with connection:
                migrate_v6_to_v7(connection)
                connection.execute(
                    """INSERT INTO gp_details
                       (id, practice_name, address_line_1, address_line_2, town_city, county, postcode,
                        telephone, email, revision)
                       VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (*FIELDS[1:], "b" * 32),
                )
                connection.execute("PRAGMA user_version = 7")

    def test_gp_name_migration_preserves_existing_practice_and_allows_edit(self):
        self.create_v7_database()
        initialize_database(self.database)
        snapshot = load_gp_details(self.database)
        self.assertEqual(snapshot.details.values(), ("", *FIELDS[1:]))
        updated = save_gp_details(self.database, snapshot, replace(snapshot.details, practitioner_name=FIELDS[0]))
        self.assertEqual(load_gp_details(self.database), updated)
        self.assertEqual(updated.details.values(), FIELDS)
        backup = next(self.directory.glob("readings.pre-gp-name-*.sqlite3"))
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 7)
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("SELECT practice_name FROM gp_details").fetchone()[0], FIELDS[1])

    def test_gp_name_migration_or_backup_failure_leaves_previous_data_unchanged(self):
        for failure in ("backup", "migration"):
            with self.subTest(failure=failure):
                self.database = self.directory / f"name-{failure}.sqlite3"
                self.create_v7_database()
                if failure == "backup":
                    target = "bp_app.schema.backup_v7_database"
                    action = OSError("backup failed")
                    error_type = OSError
                else:
                    target = "bp_app.schema.migrate_v7_to_v8"

                    def action(connection):
                        migrate_v7_to_v8(connection)
                        raise sqlite3.OperationalError("migration failed")

                    error_type = sqlite3.OperationalError
                with patch(target, side_effect=action), self.assertRaises(error_type):
                    initialize_database(self.database)
                with closing(sqlite3.connect(self.database)) as connection:
                    self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 7)
                    self.assertEqual(connection.execute("SELECT practice_name FROM gp_details").fetchone()[0], FIELDS[1])
                    self.assertNotIn("practitioner_name", [
                        column[1] for column in connection.execute("PRAGMA table_info(gp_details)")
                    ])

    def test_backup_or_migration_failure_leaves_existing_database_unchanged(self):
        for failure in ("backup", "migration"):
            with self.subTest(failure=failure):
                self.database = self.directory / f"{failure}.sqlite3"
                self.create_v6_database()
                if failure == "backup":
                    target = "bp_app.schema.backup_v6_database"
                    action = OSError("backup failed")
                    error_type = OSError
                else:
                    target = "bp_app.schema.migrate_v6_to_v7"

                    def action(connection):
                        migrate_v6_to_v7(connection)
                        raise sqlite3.OperationalError("migration failed")

                    error_type = sqlite3.OperationalError
                with patch(target, side_effect=action), self.assertRaises(error_type):
                    initialize_database(self.database)
                with closing(sqlite3.connect(self.database)) as connection:
                    self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 6)
                    self.assertEqual(connection.execute("SELECT name FROM personal_details").fetchone()[0], "Example Patient")
                    self.assertIsNone(connection.execute(
                        "SELECT name FROM sqlite_master WHERE name='gp_details'"
                    ).fetchone())

    def test_gp_backup_moves_with_legacy_database(self):
        legacy = self.directory / "old"
        legacy.mkdir()
        self.database = legacy / "readings.sqlite3"
        self.create_v6_database()
        initialize_database(self.database)
        backup = next(legacy.glob("readings.pre-gp-details-*.sqlite3"))
        destination = prepare_database_path(self.directory, legacy)
        self.assertEqual((destination.parent / backup.name).read_bytes(), backup.read_bytes())

    def test_settings_save_reopen_conflict_and_unsaved_navigation(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = ReadingDisplay(root, self.directory, self.directory, self.database)
        app.tabs.select(app.settings)
        root.update()
        editor = app.settings.gp_details
        self.assertTrue(all(not entry.instate(["disabled"]) for entry in editor.entries))
        for variable, value in zip(editor.values, FIELDS):
            variable.set(value)
        editor.save_button.invoke()
        self.assertEqual(load_gp_details(self.database).details.values(), FIELDS)
        app.tabs.select(app.history_tab)
        root.update()
        app.tabs.select(app.settings)
        root.update()
        self.assertEqual(tuple(variable.get() for variable in editor.values), FIELDS)

        editor.values[1].set("Unsaved Practice")
        with patch("bp_app.gp_details_view.messagebox.askyesnocancel", return_value=None):
            app.tabs.select(app.history_tab)
            root.update()
            self.assertEqual(app.tabs.select(), str(app.settings))
            app.close()
            self.assertTrue(root.winfo_exists())
        saved = load_gp_details(self.database)
        save_gp_details(self.database, saved, replace(saved.details, practice_name="Changed Elsewhere"))
        with patch("bp_app.gp_details_view.messagebox.showerror") as error:
            editor.save_button.invoke()
        error.assert_called_once()
        self.assertEqual(editor.values[1].get(), "Unsaved Practice")
        with (
            patch("bp_app.gp_details_view.load_gp_details", side_effect=sqlite3.DatabaseError("unavailable")),
            patch("bp_app.gp_details_view.messagebox.showerror") as error,
        ):
            editor.cancel_button.invoke()
        error.assert_called_once()
        self.assertEqual(editor.values[1].get(), "Unsaved Practice")
        self.assertTrue(editor.is_dirty())
        editor.cancel_button.invoke()
        self.assertEqual(editor.values[1].get(), "Changed Elsewhere")
        self.assertFalse(editor.is_dirty())

    def test_gp_and_personal_unsaved_changes_are_independent(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = ReadingDisplay(root, self.directory, self.directory, self.database)
        app.tabs.select(app.settings)
        root.update()
        personal = app.settings.personal_details
        gp = app.settings.gp_details
        personal.values[0].set("Unsaved Patient")
        gp.values[1].set("Example Practice")
        with patch("bp_app.personal_details_view.messagebox.askyesnocancel", return_value=None):
            app.tabs.select(app.history_tab)
            root.update()
        self.assertEqual(app.tabs.select(), str(app.settings))
        self.assertEqual(personal.values[0].get(), "Unsaved Patient")
        self.assertEqual(gp.values[1].get(), "Example Practice")
        with patch("bp_app.personal_details_view.messagebox.askyesnocancel", side_effect=(False, True)):
            app.tabs.select(app.history_tab)
            root.update()
        self.assertEqual(app.tabs.select(), app.history_tab)
        self.assertEqual(load_gp_details(self.database).details.practice_name, "Example Practice")
        self.assertEqual(personal.values[0].get(), "")

    def test_gp_advisory_is_visible_in_default_window(self):
        root = tk.Tk()
        root.attributes("-alpha", 0.0)
        self.addCleanup(root.destroy)
        app = ReadingDisplay(root, self.directory, self.directory, self.database)
        app.tabs.select(app.settings)
        root.update()
        editor = app.settings.gp_details
        headings = font.nametofont(ttk.Style(root).lookup("TLabelframe.Label", "font"), root=root)
        default = font.nametofont("TkDefaultFont", root=root)
        self.assertEqual(headings.actual("weight"), "bold")
        self.assertGreater(abs(headings.actual("size")), abs(default.actual("size")))
        labels = [
            widget.cget("text") for widget in editor.winfo_children()
            if widget.winfo_class() == "TLabel" and int(widget.grid_info()["column"]) == 0
        ]
        self.assertEqual(labels[:2], ["General practitioner name", "Practice name"])
        advisory = next(
            widget for widget in editor.winfo_children()
            if widget.winfo_class() == "TLabel" and "Before emailing" in widget.cget("text")
        )
        self.assertIn("patient-identifiable information securely", advisory.cget("text"))
        self.assertTrue(advisory.winfo_viewable())
        self.assertLessEqual(advisory.winfo_rooty() + advisory.winfo_height(), root.winfo_rooty() + root.winfo_height())

    def test_unsaved_changes_can_be_saved_or_discarded(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = ReadingDisplay(root, self.directory, self.directory, self.database)
        app.tabs.select(app.settings)
        root.update()
        editor = app.settings.gp_details
        editor.values[1].set("Example Practice")
        with patch("bp_app.gp_details_view.messagebox.askyesnocancel", return_value=True):
            app.tabs.select(app.history_tab)
            root.update()
        self.assertEqual(load_gp_details(self.database).details.practice_name, "Example Practice")
        app.tabs.select(app.settings)
        root.update()
        editor.values[1].set("Discarded")
        with patch("bp_app.gp_details_view.messagebox.askyesnocancel", return_value=False):
            app.tabs.select(app.history_tab)
            root.update()
        self.assertEqual(load_gp_details(self.database).details.practice_name, "Example Practice")
        self.assertEqual(editor.values[1].get(), "Example Practice")

    def test_load_failure_disables_editing_until_retry(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = ReadingDisplay(root, self.directory, self.directory, self.database)
        with (
            patch("bp_app.gp_details_view.load_gp_details", side_effect=sqlite3.DatabaseError("unavailable")),
            patch("bp_app.gp_details_view.messagebox.showerror") as error,
        ):
            app.tabs.select(app.settings)
            root.update()
        error.assert_called_once()
        editor = app.settings.gp_details
        self.assertTrue(all(entry.instate(["disabled"]) for entry in editor.entries))
        editor.reload_button.invoke()
        self.assertTrue(all(not entry.instate(["disabled"]) for entry in editor.entries))
