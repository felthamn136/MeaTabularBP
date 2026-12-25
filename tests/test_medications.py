import gc
import sqlite3
import tempfile
import tkinter as tk
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from bp_app.display import ReadingDisplay
from bp_app.medications import (
    EventInput, MedicationConflictError, MedicationInput, load_medication_workspace,
    save_medication, save_medication_event,
)
from bp_app.paths import prepare_database_path
from bp_app.schema import (
    SCHEMA_VERSION, connect_database, initialize_database, migrate_v3_to_v4, migrate_v4_to_v5,
    migrate_v5_to_v6, migrate_v6_to_v7, migrate_v7_to_v8, migrate_v8_to_v9,
)
from tests.test_targets import create_v3_database


MEDICATION = MedicationInput("Example medicine", "8 mg", "Once daily", "2026-01-01", "", "active")
EVENT = EventInput("2026-01-02", "taken", "04:30", "Patient-reported note")


class MedicationTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.directory = Path(self.folder.name)
        self.database = self.directory / "readings.sqlite3"

    def create_v8_database(self):
        create_v3_database(self.database)
        with closing(connect_database(self.database)) as connection:
            with connection:
                migrate_v3_to_v4(connection)
                migrate_v4_to_v5(connection)
                migrate_v5_to_v6(connection)
                migrate_v6_to_v7(connection)
                migrate_v7_to_v8(connection)
                connection.execute(
                    """INSERT INTO personal_details
                       (id, name, date_of_birth, address_line_1, address_line_2, town_city, county, postcode,
                        telephone, email, chi_number, health_reference, revision)
                       VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    ("Example Patient", "2000-02-29", "Address", "", "Town", "", "AA1 1AA",
                     "0123456", "", "", "", "a" * 32),
                )
                connection.execute("PRAGMA user_version = 8")

    def test_explicit_events_archive_and_edit_do_not_infer_missing_doses(self):
        self.assertEqual(load_medication_workspace(self.database), ((), ()))
        self.assertFalse(self.database.exists())
        record_id = save_medication(self.database, MEDICATION)
        medications, events = load_medication_workspace(self.database)
        self.assertEqual(len(medications), 1)
        self.assertEqual(medications[0].medication_id, record_id)
        self.assertEqual(events, ())
        first_id = save_medication_event(self.database, medications[0], EVENT)
        medications, _ = load_medication_workspace(self.database)
        second_id = save_medication_event(self.database, medications[0], replace(EVENT, reported_status="unsure"))
        self.assertNotEqual(first_id, second_id)
        medications, events = load_medication_workspace(self.database)
        self.assertEqual({event.reported_status for event in events}, {"taken", "unsure"})
        first = next(event for event in events if event.event_id == first_id)
        save_medication_event(self.database, medications[0], replace(EVENT, reported_status="not_taken"), first)
        medications, _ = load_medication_workspace(self.database)
        save_medication(self.database, replace(MEDICATION, status="archived"), medications[0])
        medications, events = load_medication_workspace(self.database)
        self.assertEqual(medications[0].status, "archived")
        self.assertEqual({event.reported_status for event in events}, {"not_taken", "unsure"})
        self.assertTrue(all(event.medication_id == record_id for event in events))

    def test_rejects_invalid_input_without_creating_data(self):
        for data in (
            replace(MEDICATION, name=""), replace(MEDICATION, name="Bad\nname"),
            replace(MEDICATION, start_date="2026-02-30"), replace(MEDICATION, end_date="2025-12-31"),
            replace(MEDICATION, status="unknown"),
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                save_medication(self.database, data)
        self.assertFalse(self.database.exists())
        save_medication(self.database, MEDICATION)
        medication = load_medication_workspace(self.database)[0][0]
        for event in (
            replace(EVENT, event_date=""), replace(EVENT, event_date="2026-02-30"),
            replace(EVENT, reported_status=""), replace(EVENT, actual_time="24:00"),
            replace(EVENT, notes="bad\x00note"),
        ):
            with self.subTest(event=event), self.assertRaises(ValueError):
                save_medication_event(self.database, medication, event)
        self.assertEqual(load_medication_workspace(self.database)[1], ())

    def test_stale_medication_or_event_cannot_overwrite(self):
        save_medication(self.database, MEDICATION)
        medication = load_medication_workspace(self.database)[0][0]
        save_medication_event(self.database, medication, EVENT)
        medications, events = load_medication_workspace(self.database)
        medication, old_event = medications[0], events[0]
        save_medication_event(self.database, medication, replace(EVENT, notes="Updated"), old_event)
        medication = load_medication_workspace(self.database)[0][0]
        with self.assertRaises(MedicationConflictError):
            save_medication_event(self.database, medication, EVENT, old_event)
        save_medication(self.database, replace(MEDICATION, strength="10 mg"), medication)
        with self.assertRaises(MedicationConflictError):
            save_medication(self.database, MEDICATION, medication)
        with self.assertRaises(MedicationConflictError):
            save_medication_event(self.database, medication, EVENT)
        medications, events = load_medication_workspace(self.database)
        self.assertEqual(medications[0].strength, "10 mg")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].notes, "Updated")

    def test_same_named_medications_keep_distinct_event_links(self):
        first_id = save_medication(self.database, MEDICATION)
        second_id = save_medication(self.database, replace(MEDICATION, strength="different strength"))
        medications, _ = load_medication_workspace(self.database)
        second = next(item for item in medications if item.medication_id == second_id)
        save_medication_event(self.database, second, EVENT)
        medications, events = load_medication_workspace(self.database)
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(events[0].medication_id, second_id)
        self.assertEqual(next(item for item in medications if item.medication_id == second_id).strength, "different strength")

    def test_v8_upgrade_backs_up_and_preserves_patient_data(self):
        self.create_v8_database()
        initialize_database(self.database)
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM readings").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT name FROM personal_details").fetchone()[0], "Example Patient")
        backup = next(self.directory.glob("readings.pre-medication-*.sqlite3"))
        with closing(sqlite3.connect(backup)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 8)
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("SELECT name FROM personal_details").fetchone()[0], "Example Patient")
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_master WHERE name='medications'"
            ).fetchone())
        self.assertEqual(load_medication_workspace(self.database), ((), ()))

    def test_backup_or_migration_failure_leaves_original_unchanged(self):
        for failure in ("backup", "migration"):
            with self.subTest(failure=failure):
                self.database = self.directory / f"{failure}.sqlite3"
                self.create_v8_database()
                if failure == "backup":
                    target = "bp_app.schema.backup_v8_database"
                    action = OSError("backup failed")
                    error_type = OSError
                else:
                    target = "bp_app.schema.migrate_v8_to_v9"

                    def action(connection):
                        migrate_v8_to_v9(connection)
                        raise sqlite3.OperationalError("migration failed")

                    error_type = sqlite3.OperationalError
                with patch(target, side_effect=action), self.assertRaises(error_type):
                    initialize_database(self.database)
                with closing(sqlite3.connect(self.database)) as connection:
                    self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 8)
                    self.assertEqual(connection.execute("SELECT name FROM personal_details").fetchone()[0], "Example Patient")
                    self.assertIsNone(connection.execute(
                        "SELECT name FROM sqlite_master WHERE name='medications'"
                    ).fetchone())

    def test_backup_moves_with_legacy_database(self):
        legacy = self.directory / "old"
        legacy.mkdir()
        self.database = legacy / "readings.sqlite3"
        self.create_v8_database()
        initialize_database(self.database)
        backup = next(legacy.glob("readings.pre-medication-*.sqlite3"))
        destination = prepare_database_path(self.directory, legacy)
        self.assertEqual((destination.parent / backup.name).read_bytes(), backup.read_bytes())


class MedicationViewTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.data = Path(self.folder.name)
        self.database = self.data / "readings.sqlite3"
        self.root = tk.Tk()
        self.root.attributes("-alpha", 0.0)
        self.addCleanup(self.root.destroy)
        self.app = ReadingDisplay(self.root, self.data, self.data, self.database)
        self.root.update()
        self.app.tabs.select(self.app.medication_register)
        self.root.update()
        self.view = self.app.medication_register

    def add_medication(self):
        self.view.add_button.invoke()
        dialog = self.view.dialog
        for variable, value in zip(dialog.variables, (
            "Example medicine", "8 mg", "Once daily", "01/01/2026", "", "Active",
        )):
            variable.set(value)
        dialog.save_button.invoke()
        self.root.update()

    def test_add_record_edit_archive_and_restore(self):
        self.assertEqual(self.app.tabs.tab(self.view, "state"), "normal")
        self.assertEqual(len(self.view.event_table.get_children()), 0)
        self.add_medication()
        medication_id = self.view.medication_table.selection()[0]
        self.assertEqual(self.view.medication_table.item(medication_id, "values")[3], "01/01/2026")
        self.view.record_button.invoke()
        event = self.view.dialog
        self.assertEqual(event.reported_status.get(), "")
        with patch("bp_app.medication_view.messagebox.showerror") as error:
            event.save_button.invoke()
        error.assert_called_once()
        self.assertTrue(event.winfo_exists())
        event.event_date.set("02/01/2026")
        event.reported_status.set("Taken")
        event.actual_time.set("04:30")
        event.notes.insert("1.0", "First line\nSecond line")
        event.save_button.invoke()
        self.root.update()
        event_id = self.view.event_table.selection()[0]
        self.assertEqual(self.view.event_table.item(event_id, "values")[:4], (
            "02/01/2026", "Example medicine", "Taken", "04:30",
        ))
        self.assertEqual(load_medication_workspace(self.database)[1][0].notes, "First line\nSecond line")
        self.view.edit_event_button.invoke()
        self.view.dialog.reported_status.set("Unsure")
        self.view.dialog.save_button.invoke()
        self.assertEqual(self.view.event_table.item(event_id, "values")[2], "Unsure")
        self.view.medication_table.selection_set(medication_id)
        with patch("bp_app.medication_view.messagebox.askyesno", return_value=True):
            self.view.archive_button.invoke()
        self.assertEqual(self.view.medication_table.item(medication_id, "values")[-1], "Archived")
        self.assertEqual(len(self.view.event_table.get_children()), 1)
        self.view.edit_button.invoke()
        self.view.dialog.variables[5].set("Active")
        self.view.dialog.save_button.invoke()
        self.assertEqual(self.view.medication_table.item(medication_id, "values")[-1], "Active")
        self.app.tabs.select(self.app.dashboard)
        self.root.update()
        self.app.tabs.select(self.view)
        self.root.update()
        self.assertEqual(len(self.view.medication_table.get_children()), 1)
        self.assertEqual(len(self.view.event_table.get_children()), 1)

    def test_renaming_linked_medication_requires_confirmation(self):
        self.add_medication()
        self.view.record_button.invoke()
        self.view.dialog.reported_status.set("Not taken")
        self.view.dialog.save_button.invoke()
        self.view.edit_button.invoke()
        self.view.dialog.variables[0].set("Corrected name")
        with patch("bp_app.medication_view.messagebox.askyesno", return_value=False) as confirm:
            self.view.dialog.save_button.invoke()
        confirm.assert_called_once()
        self.assertEqual(load_medication_workspace(self.database)[0][0].name, "Example medicine")
        self.assertTrue(self.view.dialog.winfo_exists())
        with patch("bp_app.medication_view.messagebox.askyesno", return_value=True):
            self.view.dialog.save_button.invoke()
        event_id = self.view.event_table.get_children()[0]
        self.assertEqual(self.view.event_table.item(event_id, "values")[1], "Corrected name")

    def test_event_added_elsewhere_prevents_unwarned_stale_rename(self):
        self.add_medication()
        self.view.edit_button.invoke()
        dialog = self.view.dialog
        dialog.variables[0].set("Different name")
        medication = load_medication_workspace(self.database)[0][0]
        save_medication_event(self.database, medication, EVENT)
        with patch("bp_app.medication_view.messagebox.showerror") as error:
            dialog.save_button.invoke()
        error.assert_called_once()
        self.assertTrue(dialog.winfo_exists())
        medications, events = load_medication_workspace(self.database)
        self.assertEqual(medications[0].name, "Example medicine")
        self.assertEqual(len(events), 1)
        with patch("bp_app.medication_view.messagebox.askyesno", return_value=True):
            dialog.close()

    def test_cancel_keeps_dialog_until_discard_confirmed(self):
        self.view.add_button.invoke()
        dialog = self.view.dialog
        dialog.variables[0].set("Unsaved")
        with patch("bp_app.medication_view.messagebox.askyesno", return_value=False):
            dialog.close()
        self.assertTrue(dialog.winfo_exists())
        with patch("bp_app.medication_view.messagebox.askyesno", return_value=True):
            dialog.close()
        self.assertEqual(load_medication_workspace(self.database), ((), ()))

    def test_refresh_failure_blocks_edits_and_retry_recovers(self):
        self.add_medication()
        with (
            patch("bp_app.medication_view.load_medication_workspace", side_effect=sqlite3.DatabaseError("unavailable")),
            patch("bp_app.medication_view.messagebox.showerror") as error,
        ):
            self.assertFalse(self.view.refresh())
            error.assert_called_once()
        with patch("bp_app.medication_view.messagebox.showerror") as error:
            self.view.add_button.invoke()
        error.assert_called_once()
        self.assertTrue(self.view.refresh())
        self.assertEqual(len(self.view.medication_table.get_children()), 1)

    def test_saved_record_is_not_duplicated_when_refresh_fails(self):
        self.view.add_button.invoke()
        dialog = self.view.dialog
        dialog.variables[0].set("Example medicine")
        with (
            patch("bp_app.medication_view.load_medication_workspace", side_effect=sqlite3.DatabaseError("unavailable")),
            patch("bp_app.medication_view.messagebox.showerror") as error,
        ):
            dialog.save_button.invoke()
        error.assert_called_once()
        self.assertFalse(dialog.winfo_exists())
        self.assertIn("saved, but refresh failed", self.view.status.get())
        self.assertEqual(len(load_medication_workspace(self.database)[0]), 1)
        self.assertTrue(self.view.refresh())
        self.assertEqual(len(self.view.medication_table.get_children()), 1)
