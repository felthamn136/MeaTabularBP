import gc
import subprocess
import sqlite3
import sys
import tempfile
import time
import tkinter as tk
import unittest
from datetime import date, datetime, time as datetime_time, timedelta
from pathlib import Path
from unittest.mock import patch

from bp_app.notes import load_note, save_note
from bp_app.service import transfer_readings
from bp_app.sessions import assign_readings, create_session, unassign_reading
from bp_app.targets import Targets, load_targets, save_targets
import bp_test_display
from bp_test_display import (
    ReadingDisplay,
    archive_readings,
    download_readings,
    load_archive,
    load_readings,
    new_test_folder,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ReadingTests(unittest.TestCase):
    def setUp(self):
        # Finalize Tk variables on the Tk thread before a later transfer worker runs.
        self.addCleanup(gc.collect)

    def test_settings_backup_uses_selected_path_and_reports_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database, backup = data / "readings.sqlite3", data / "backup.sqlite3"
            archive_readings(database, [("2026-01-01 10:00:00", 120, 80, 70, 0, 0)])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            with (
                patch("bp_app.settings.filedialog.asksaveasfilename", return_value=str(backup)),
                patch("bp_app.settings.messagebox.showinfo") as success,
                patch("bp_app.settings.messagebox.showerror") as error,
            ):
                app.settings.backup_button.invoke()
                success.assert_called_once()
                self.assertEqual(load_archive(backup), load_archive(database))
                app.settings.backup_button.invoke()
                error.assert_called_once()
                self.assertEqual(load_archive(backup), load_archive(database))

    def test_settings_validate_save_edit_and_reopen_targets(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            self.assertEqual(app.tabs.tab(app.settings, "state"), "normal")
            app.tabs.select(app.settings)
            root.update()
            settings = app.settings
            self.assertEqual(settings.save_button.cget("text"), "Save Ranges")
            self.assertEqual(settings.reload_button.cget("text"), "Reload Ranges")
            self.assertEqual([variable.get() for variable in settings.values], ["", "", "", ""])
            self.assertFalse(database.exists())
            for variable, value in zip(settings.values, ("140", "120", "60", "90")):
                variable.set(value)
            with patch("bp_app.settings.messagebox.showerror") as error:
                settings.save_button.invoke()
            error.assert_called_once()
            self.assertFalse(database.exists())
            self.assertEqual(settings.values[0].get(), "140")
            settings.values[0].set("100")
            settings.save_button.invoke()
            self.assertEqual(load_targets(database).targets, Targets(100, 120, 60, 90))
            self.assertTrue(settings.save_button.instate(["disabled"]))
            settings.values[1].set("135")
            settings.save_button.invoke()
            self.assertEqual(load_targets(database).targets, Targets(100, 135, 60, 90))
            app.tabs.select(app.history_tab)
            root.update()
            app.tabs.select(settings)
            root.update()
            self.assertEqual([variable.get() for variable in settings.values], ["100", "135", "60", "90"])

    def test_settings_unsaved_changes_are_protected_on_tab_change_and_close(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, data / "readings.sqlite3")
            app.tabs.select(app.settings)
            root.update()
            for variable, value in zip(app.settings.values, ("100", "140", "60", "90")):
                variable.set(value)
            with patch("bp_app.settings.messagebox.askyesnocancel", return_value=None):
                app.tabs.select(app.history_tab)
                root.update()
                self.assertEqual(app.tabs.select(), str(app.settings))
                app.close()
                self.assertTrue(root.winfo_exists())
            self.assertEqual(app.settings.values[0].get(), "100")
            with patch("bp_app.settings.messagebox.askyesnocancel", return_value=True):
                app.tabs.select(app.history_tab)
                root.update()
            self.assertEqual(app.tabs.select(), app.history_tab)
            self.assertEqual(load_targets(app.database).targets, Targets(100, 140, 60, 90))
            app.tabs.select(app.settings)
            root.update()
            app.settings.values[0].set("110")
            with patch("bp_app.settings.messagebox.askyesnocancel", return_value=False):
                app.tabs.select(app.history_tab)
                root.update()
            self.assertEqual(load_targets(app.database).targets.systolic_lower, 100)
            self.assertEqual(app.settings.values[0].get(), "100")

    def test_settings_conflict_and_load_errors_keep_unsaved_values(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            original = save_targets(database, load_targets(database), Targets(100, 140, 60, 90))
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.settings)
            root.update()
            settings = app.settings
            settings.values[0].set("110")
            saved_elsewhere = save_targets(database, original, Targets(105, 140, 60, 90))
            with patch("bp_app.settings.messagebox.showerror") as error:
                settings.save_button.invoke()
            error.assert_called_once()
            self.assertEqual(settings.values[0].get(), "110")
            self.assertEqual(load_targets(database), saved_elsewhere)
            with (
                patch("bp_app.settings.load_targets", side_effect=sqlite3.DatabaseError("unavailable")),
                patch("bp_app.settings.messagebox.showerror") as error,
            ):
                settings.cancel_button.invoke()
            error.assert_called_once()
            self.assertEqual(settings.values[0].get(), "110")
            self.assertTrue(settings.is_dirty())
            settings.cancel_button.invoke()
            self.assertEqual(settings.values[0].get(), "105")
            self.assertFalse(settings.is_dirty())

    def test_settings_load_failure_disables_editing_until_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, data / "readings.sqlite3")
            with (
                patch("bp_app.settings.load_targets", side_effect=sqlite3.DatabaseError("unavailable")),
                patch("bp_app.settings.messagebox.showerror") as error,
            ):
                app.tabs.select(app.settings)
                root.update()
            error.assert_called_once()
            self.assertTrue(all(entry.instate(["disabled"]) for entry in app.settings.entries))
            self.assertTrue(app.settings.save_button.instate(["disabled"]))
            self.assertIn("Could not load", app.settings.status.get())
            app.settings.reload_button.invoke()
            self.assertTrue(all(not entry.instate(["disabled"]) for entry in app.settings.entries))

    def test_startup_reports_relocation_errors(self):
        with (
            patch("sys.argv", ["bp_test_display.py"]),
            patch("bp_test_display.tk.Tk") as root,
            patch("bp_test_display.set_application_icon"),
            patch("bp_test_display.prepare_database_path", side_effect=OSError("relocation failed")),
            patch("bp_test_display.messagebox.showerror") as showerror,
        ):
            with self.assertRaises(SystemExit) as result:
                bp_test_display.main()
            self.assertEqual(result.exception.code, 1)
            showerror.assert_called_once_with(
                "Could not locate readings database", "relocation failed", parent=root.return_value
            )
            root.return_value.destroy.assert_called_once()

    def test_startup_marks_database_and_refuses_missing_database_on_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            database = home / "SQLite_UserDate" / "readings.sqlite3"
            legacy = home / "MeaTabularBP" / "readings"
            with (
                patch("sys.argv", ["bp_test_display.py"]),
                patch.dict("os.environ", {"LOCALAPPDATA": str(home)}),
                patch("bp_test_display.Path.home", return_value=home),
                patch("bp_test_display.tk.Tk"),
                patch("bp_test_display.set_application_icon"),
                patch("bp_test_display.ReadingDisplay") as display,
                patch("bp_test_display.messagebox.showerror") as error,
            ):
                bp_test_display.main()
                archive_readings(database, [("2026-01-02 10:00:00", 121, 81, 71, 0, 0)])
                archive_readings(legacy / "readings.sqlite3", [("2026-01-01 10:00:00", 120, 80, 70, 0, 0)])
                database.unlink()
                with self.assertRaises(SystemExit):
                    bp_test_display.main()
                self.assertIn("database is missing", error.call_args.args[1])
                self.assertEqual(display.call_count, 1)
                self.assertFalse(database.exists())

    def test_startup_reports_preview_cleanup_failure_without_blocking_app(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            with (
                patch("sys.argv", ["bp_test_display.py"]),
                patch.dict("os.environ", {"LOCALAPPDATA": str(home)}),
                patch("bp_test_display.Path.home", return_value=home),
                patch("bp_test_display.tk.Tk"),
                patch("bp_test_display.set_application_icon"),
                patch("bp_test_display.ReadingDisplay") as display,
                patch("bp_test_display.cleanup_abandoned_previews", return_value=["locked preview"]),
                patch("bp_test_display.messagebox.showwarning") as warning,
            ):
                bp_test_display.main()
            display.assert_called_once()
            self.assertIn("locked preview", warning.call_args.args[1])

    def test_loads_all_rows_in_column_order(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "user1.csv"
            path.write_text(
                "datetime,dia,sys,bpm,mov,ihb\n"
                "2026-01-01 10:00:00,80,120,70,0,1\n"
                "2026-01-02 10:00:00,81,121,71,1,0\n",
                encoding="utf-8",
            )
            self.assertEqual(
                load_readings(path),
                [
                    ("2026-01-01 10:00:00", "120", "80", "70", "0", "1"),
                    ("2026-01-02 10:00:00", "121", "81", "71", "1", "0"),
                ],
            )

    def test_rejects_missing_columns_and_short_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "user1.csv"
            for content in (
                "datetime,sys,dia,bpm\n",
                "datetime,dia,sys,bpm,mov,ihb\n2026-01-01,80,120\n",
            ):
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_readings(path)

    def test_download_uses_read_only_options_and_propagates_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            source = directory / "source"
            source.mkdir()
            (source / "omblepy.py").touch()
            failed = subprocess.CompletedProcess([], 1, "", "connection failed")
            with patch("bp_app.omblepy_adapter.subprocess.run", return_value=failed) as run:
                with self.assertRaisesRegex(RuntimeError, "connection failed"):
                    download_readings(source, directory / "data", "11:22:33:44:55:66")
            command = run.call_args.args[0]
            self.assertEqual(command[-4:], ["-d", "HEM-7600T", "-m", "11:22:33:44:55:66"])
            self.assertNotIn("-p", command)
            self.assertNotIn("-n", command)
            self.assertNotIn("-t", command)

    def test_download_passes_selected_model_and_rejects_unsupported_models(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            (directory / "omblepy.py").touch()
            failed = subprocess.CompletedProcess([], 1, "", "connection failed")
            with patch("bp_app.omblepy_adapter.subprocess.run", return_value=failed) as run:
                with self.assertRaisesRegex(RuntimeError, "connection failed"):
                    download_readings(directory, directory / "data", "11:22:33:44:55:66", "HEM-7155T")
                self.assertEqual(run.call_args.args[0][-4:], ["-d", "HEM-7155T", "-m", "11:22:33:44:55:66"])
                with self.assertRaises(ValueError):
                    download_readings(directory, directory / "data", "11:22:33:44:55:66", "HEM-7188T")
                run.assert_called_once()

    def test_successful_download_loads_saved_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            source = directory / "source"
            data = directory / "data"
            source.mkdir()
            data.mkdir()
            (source / "omblepy.py").touch()
            (data / "user1.csv").write_text(
                "datetime,dia,sys,bpm,mov,ihb\n2026-01-01 10:00:00,80,120,70,0,0\n",
                encoding="utf-8",
            )
            with patch("bp_app.omblepy_adapter.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
                rows = download_readings(source, data, "11:22:33:44:55:66")
            self.assertEqual(len(rows), 1)
            self.assertEqual(run.call_args.kwargs["cwd"], data)
            self.assertTrue(run.call_args.kwargs["env"]["PYTHONPATH"].startswith(str(source / "deviceSpecific")))

    def test_frozen_download_uses_bundled_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            source = directory / "source"
            data = directory / "data"
            source.mkdir()
            data.mkdir()
            (source / "omblepy.py").touch()
            worker_name = "OmblepyWorker.exe" if sys.platform == "win32" else "OmblepyWorker"
            worker = directory / worker_name
            worker.touch()
            (data / "user1.csv").write_text(
                "datetime,dia,sys,bpm,mov,ihb\n2026-01-01 10:00:00,80,120,70,0,0\n",
                encoding="utf-8",
            )
            completed = subprocess.CompletedProcess([], 0, "", "")
            with (
                patch("bp_app.omblepy_adapter.sys.frozen", True, create=True),
                patch("bp_app.omblepy_adapter.sys.executable", str(directory / "app")),
                patch("bp_app.omblepy_adapter.subprocess.run", return_value=completed) as run,
            ):
                rows = download_readings(source, data, "11:22:33:44:55:66")
            self.assertEqual(len(rows), 1)
            self.assertEqual(run.call_args.args[0][:2], [str(worker), str(source / "omblepy.py")])
            self.assertEqual(run.call_args.kwargs["cwd"], data)

    def test_worker_loads_script_and_local_drivers(self):
        worker = PROJECT_ROOT / "bp_omblepy_worker.py"
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            drivers = source / "deviceSpecific"
            drivers.mkdir(parents=True)
            (drivers / "test_driver.py").write_text("VALUE = 'driver loaded'\n", encoding="utf-8")
            script = source / "omblepy.py"
            script.write_text(
                "import sys, test_driver\nprint(test_driver.VALUE)\nprint(sys.argv[1])\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(worker), str(script), "expected-argument"],
                cwd=folder,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(result.stdout.splitlines(), ["driver loaded", "expected-argument"])

    def test_project_omblepy_loads_evolv_driver_from_data_folder(self):
        source = PROJECT_ROOT / "omblepy"
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(RuntimeError, "not a valid mac address or UUID"):
                download_readings(source, Path(folder), "invalid-address")

    def test_new_test_folder_is_distinct_without_deleting_old_readings(self):
        with tempfile.TemporaryDirectory() as folder:
            data_root = Path(folder)
            old_readings = data_root / "user1.csv"
            old_readings.write_text("previous readings", encoding="utf-8")
            first = new_test_folder(data_root)
            second = new_test_folder(data_root)
            self.assertNotEqual(first, second)
            self.assertFalse(first.exists())
            self.assertEqual(old_readings.read_text(encoding="utf-8"), "previous readings")

    def test_archive_adds_only_new_timestamps_and_preserves_existing_values(self):
        first = ("2026-01-01 10:00:00", "120", "80", "70", "0", "1")
        second = ("2026-01-02 10:00:00", "121", "81", "71", "1", "0")
        conflict = ("2026-01-01 10:00:00", "145", "95", "80", "1", "0")
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            rows, added, duplicates, conflicts = archive_readings(database, [first, first])
            self.assertEqual((added, duplicates, conflicts), (1, 1, 0))
            self.assertEqual(rows, [("2026-01-01 10:00:00", 120, 80, 70, 0, 1)])

            rows, added, duplicates, conflicts = archive_readings(database, [first, conflict, second])
            self.assertEqual((added, duplicates, conflicts), (1, 1, 1))
            self.assertEqual(rows[0], ("2026-01-01 10:00:00", 120, 80, 70, 0, 1))
            self.assertEqual(len(rows), 2)
            self.assertEqual(load_archive(database), rows)

    def test_invalid_batch_does_not_save_partial_readings(self):
        first = ("2026-01-01 10:00:00", "120", "80", "70", "0", "1")
        second = ("2026-01-02 10:00:00", "121", "81", "71", "1", "0")
        invalid = ("not-a-date", "130", "85", "75", "0", "0")
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "readings.sqlite3"
            archive_readings(database, [first])
            with self.assertRaises(ValueError):
                archive_readings(database, [second, invalid])
            self.assertEqual(load_archive(database), [("2026-01-01 10:00:00", 120, 80, 70, 0, 1)])

    def test_transfer_service_preserves_existing_readings(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            source = directory / "source"
            data = directory / "data"
            source.mkdir()
            data.mkdir()
            (source / "omblepy.py").touch()
            csv_file = data / "user1.csv"
            csv_file.write_text(
                "datetime,dia,sys,bpm,mov,ihb\n2026-01-01 10:00:00,80,120,70,0,0\n",
                encoding="utf-8",
            )
            database = directory / "readings.sqlite3"
            completed = subprocess.CompletedProcess([], 0, "", "")
            with patch("bp_app.omblepy_adapter.subprocess.run", return_value=completed):
                _, added, duplicates, conflicts = transfer_readings(source, data, "11:22:33:44:55:66", database)
                self.assertEqual((added, duplicates, conflicts), (1, 0, 0))
                csv_file.write_text(
                    "datetime,dia,sys,bpm,mov,ihb\n"
                    "2026-01-01 10:00:00,95,145,80,1,1\n"
                    "2026-01-02 10:00:00,81,121,71,0,0\n",
                    encoding="utf-8",
                )
                rows, added, duplicates, conflicts = transfer_readings(source, data, "11:22:33:44:55:66", database)
            self.assertEqual((added, duplicates, conflicts), (1, 0, 1))
            self.assertEqual(rows[0], ("2026-01-01 10:00:00", 120, 80, 70, 0, 0))

    def test_display_starts_empty_and_transfers_only_after_button_click(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            (data / "user1.csv").write_text(
                "datetime,dia,sys,bpm,mov,ihb\n2026-01-01 10:00:00,80,120,70,0,0\n",
                encoding="utf-8",
            )
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            rows = [("2026-01-02 10:00:00", "121", "81", "71", "0", "0")]
            with patch("bp_app.service.download_readings", return_value=rows) as download:
                database = data / "readings.sqlite3"
                app = ReadingDisplay(root, data, data, database)
                root.update()
                self.assertEqual(len(app.table.get_children()), 0)
                download.assert_not_called()
                app.address.set("11:22:33:44:55:66")
                transfer_tab = next(tab for tab in app.tabs.tabs() if app.tabs.tab(tab, "text") == "Device Settings")
                app.tabs.select(transfer_tab)
                app.download_button.invoke()
                deadline = time.monotonic() + 5
                while app.busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.01)
                self.assertFalse(app.busy, "Transfer did not finish")
                download.assert_called_once()
                self.assertEqual(len(app.table.get_children()), 1)
                self.assertEqual(
                    app.table.item(app.table.get_children()[0], "values")[:4],
                    ("02/01/2026 10:00:00", "121", "81", "71"),
                )
                self.assertIn("Added: 1", app.status.get())
                self.assertEqual(len(load_archive(database)), 1)

    def test_display_reopens_with_saved_database_readings(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [("2026-01-01 10:00:00", "120", "80", "70", "0", "0")])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            self.assertEqual(len(app.table.get_children()), 1)
            self.assertIn("1 of 1 saved readings", app.status.get())

    def test_tab_and_popup_action_buttons_have_even_spacing(self):
        from bp_app.display import SyncErrorDialog
        from bp_app.medication_view import EventDialog, MedicationDialog

        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, data / "readings.sqlite3")

            def assert_group(frame):
                root.update()
                buttons = [child for child in frame.winfo_children() if child.winfo_class() == "TButton"]
                self.assertGreaterEqual(len(buttons), 2)
                for left, right in zip(buttons, buttons[1:]):
                    self.assertEqual(right.winfo_rootx() - left.winfo_rootx() - left.winfo_width(), 8)

            for tab, groups in (
                (app.dashboard, (app.dashboard.sync_button.master,)),
                (app.history_tab, (app.note_save_button.master,)),
                (app.measurement_sessions, (
                    app.measurement_sessions.resume_button.master, app.measurement_sessions.assign_button.master,
                )),
                (app.medication_register, (
                    app.medication_register.add_button.master, app.medication_register.record_button.master,
                )),
                (app.settings, (
                    app.settings.save_button.master, app.settings.personal_details.save_button.master,
                    app.settings.gp_details.save_button.master,
                )),
            ):
                app.tabs.select(tab)
                root.update()
                for group in groups:
                    with self.subTest(tab=str(tab), group=str(group)):
                        assert_group(group)

            app.open_manual_entry()
            assert_group(app.manual_entry_dialog.add_button.master)
            app.manual_entry_dialog.close()
            app.open_report()
            assert_group(app.report_dialog.save_button.master)
            app.report_dialog.close()
            app.open_sync()
            assert_group(app.sync_dialog.start_button.master)
            app.sync_dialog.close()
            error = SyncErrorDialog(root, "Example", "Details", data / "log", lambda: None, lambda: None)
            assert_group(error.details_button.master)
            error.close()
            for dialog_type in (MedicationDialog, EventDialog):
                dialog = dialog_type(app.medication_register)
                assert_group(dialog.save_button.master)
                dialog.close()

    def test_dashboard_preview_can_be_opened_and_history_remains_accessible(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, data / "readings.sqlite3")
            history = app.history_tab
            dashboard = next(tab for tab in app.tabs.tabs() if app.tabs.tab(tab, "text") == "Dashboard")
            self.assertEqual(app.tabs.select(), dashboard)
            self.assertIsNotNone(app.dashboard.chart_data)
            self.assertEqual(app.tabs.tab(dashboard, "state"), "normal")
            app.tabs.select(dashboard)
            root.update()
            self.assertEqual(app.tabs.select(), dashboard)
            widgets = [root.nametowidget(dashboard)]
            for widget in widgets:
                widgets.extend(widget.winfo_children())
            buttons = [widget for widget in widgets if widget.winfo_class() == "TButton"]
            self.assertTrue(buttons)
            self.assertTrue(app.dashboard.sync_button.instate(["!disabled"]))
            self.assertTrue(app.dashboard.manual_entry_button.instate(["!disabled"]))
            self.assertTrue(app.dashboard.statistics_button.instate(["!disabled"]))
            self.assertTrue(app.dashboard.import_csv_button.instate(["!disabled"]))
            self.assertTrue(app.dashboard.refresh_button.instate(["!disabled"]))
            self.assertTrue(app.dashboard.report_button.instate(["!disabled"]))
            self.assertTrue(app.dashboard.assessment_button.instate(["!disabled"]))
            self.assertTrue(app.dashboard.monitoring_protocol_button.instate(["!disabled"]))
            self.assertEqual(app.dashboard.monitoring_protocol_button.cget("text"), "Prompted BP Protocol")
            app.dashboard.report_button.invoke()
            self.assertEqual(app.report_dialog.title(), "Generate GP Report")
            self.assertTrue(app.report_dialog.close())
            app.dashboard.assessment_button.invoke()
            self.assertEqual(app.assessment_dialog.title(), "Home Monitoring Assessment")
            app.assessment_dialog.close()
            app.dashboard.monitoring_protocol_button.invoke()
            self.assertEqual(app.monitoring_protocol_dialog.title(), "Prompted blood pressure monitoring protocol")
            protocol_dialog = app.monitoring_protocol_dialog
            app.dashboard.monitoring_protocol_button.invoke()
            self.assertIs(app.monitoring_protocol_dialog, protocol_dialog)
            app.monitoring_protocol_dialog.close()
            self.assertTrue(all(
                widget.instate(["disabled"]) for widget in buttons
                if widget not in (
                    app.dashboard.sync_button, app.dashboard.statistics_button, app.dashboard.refresh_button,
                    app.dashboard.report_button, app.dashboard.manual_entry_button, app.dashboard.import_csv_button,
                    app.dashboard.assessment_button, app.dashboard.monitoring_protocol_button,
                )
            ))
            self.assertTrue(any(widget.winfo_class() == "Canvas" for widget in widgets))
            chart_display = app.dashboard.chart_display
            self.assertTrue(chart_display.instate(["readonly"]))
            self.assertEqual(
                tuple(chart_display.cget("values")),
                ("Individual Measurements", "Morning Sessions", "Evening Sessions"),
            )
            self.assertEqual(chart_display.get(), "Individual Measurements")
            for index in (1, 2):
                chart_display.current(index)
                chart_display.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(chart_display.current(), index)
            period = app.dashboard.period
            self.assertEqual(period.get(), "24 Hrs")
            self.assertTrue(period.instate(["readonly"]))
            self.assertEqual(tuple(period.cget("values")), ("24 Hrs", "7 Days", "30 Days", "Custom", "All Readings"))
            for index, option in enumerate(period.cget("values")):
                period.current(index)
                period.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(period.get(), option)
                self.assertEqual(app.range_dropdown.get(), "All Readings")
            app.tabs.select(history)
            root.update()
            self.assertEqual(app.tabs.select(), history)

    def test_dashboard_is_loaded_on_startup_with_saved_readings_and_ranges(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            today = date.today()
            yesterday = today - timedelta(days=1)
            archive_readings(database, [
                (f"{today.isoformat()} 09:00:00", 120, 80, 65, 0, 0),
                (f"{yesterday.isoformat()} 09:00:00", 140, 90, 75, 0, 0),
            ])
            save_targets(database, load_targets(database), Targets(100, 140, 60, 90))
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            root.update()
            self.assertEqual(app.tabs.select(), str(app.dashboard))
            self.assertEqual(app.active_tab, str(app.dashboard))
            self.assertEqual(app.dashboard.chart_data.reading_count, 1)
            self.assertEqual(app.dashboard.chart_data.total, 2)
            self.assertTrue(app.dashboard.chart.find_withtag("raw-point"))
            self.assertFalse(app.dashboard.target_checkbox.instate(["disabled"]))
            self.assertTrue(app.dashboard.show_target_bands.get())
            self.assertEqual(len(app.dashboard.chart.find_withtag("target-band")), 2)
            self.assertEqual(app.dashboard.period.get(), "24 Hrs")
            self.assertEqual(app.dashboard.chart_display.get(), "Individual Measurements")
            self.assertEqual(app.dashboard.accessibility.get(), "Normal Vision")
            self.assertEqual(app.dashboard.line_style.get(), "Straight Lines (Raw)")
            self.assertIn("individual readings", app.dashboard.summary_text.get())
            app.tabs.select(app.history_tab)
            root.update()
            self.assertEqual(len(app.table.get_children()), 2)
            app.tabs.select(app.dashboard)
            root.update()
            app.dashboard.target_checkbox.invoke()
            app.dashboard.period.set("7 Days")
            app.dashboard.period.event_generate("<<ComboboxSelected>>")
            app.dashboard.chart_display.set("Morning Sessions")
            app.dashboard.chart_display.event_generate("<<ComboboxSelected>>")
            app.dashboard.accessibility.set("Tritanopia")
            app.dashboard.accessibility.event_generate("<<ComboboxSelected>>")
            app.dashboard.line_style.set("Hybrid (Raw Dots + Smooth Line)")
            app.dashboard.line_style.event_generate("<<ComboboxSelected>>")
            app.tabs.select(app.history_tab)
            root.update()
            app.tabs.select(app.dashboard)
            root.update()
            self.assertFalse(app.dashboard.show_target_bands.get())
            self.assertEqual(app.dashboard.period.get(), "7 Days")
            self.assertEqual(app.dashboard.chart_display.get(), "Morning Sessions")
            self.assertEqual(app.dashboard.accessibility.get(), "Tritanopia")
            self.assertEqual(app.dashboard.line_style.get(), "Hybrid (Raw Dots + Smooth Line)")

            next_root = tk.Tk()
            next_root.attributes("-alpha", 0.0)
            self.addCleanup(next_root.destroy)
            next_app = ReadingDisplay(next_root, data, data, database)
            next_root.update()
            self.assertTrue(next_app.dashboard.show_target_bands.get())
            self.assertEqual(next_app.dashboard.period.get(), "24 Hrs")
            self.assertEqual(next_app.dashboard.chart_display.get(), "Individual Measurements")
            self.assertEqual(next_app.dashboard.accessibility.get(), "Normal Vision")
            self.assertEqual(next_app.dashboard.line_style.get(), "Straight Lines (Raw)")

    def test_dashboard_startup_reports_read_failure_and_can_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [(f"{date.today().isoformat()} 09:00:00", 120, 80, 65, 0, 0)])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            with (
                patch("bp_app.display.load_archive", side_effect=sqlite3.DatabaseError("unavailable")),
                patch("bp_app.display.messagebox.showerror") as error,
            ):
                app = ReadingDisplay(root, data, data, database)
                root.update()
            error.assert_called_once()
            self.assertEqual(app.tabs.select(), str(app.dashboard))
            self.assertIsNone(app.dashboard.chart_data)
            self.assertIn("Could not load readings", app.dashboard.summary_text.get())
            app.tabs.select(app.history_tab)
            root.update()
            app.tabs.select(app.dashboard)
            root.update()
            self.assertEqual(app.dashboard.chart_data.reading_count, 1)

    def test_dashboard_custom_dates_use_history_calendar_without_filtering(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, data / "readings.sqlite3")
            dashboard = next(tab for tab in app.tabs.tabs() if app.tabs.tab(tab, "text") == "Dashboard")
            app.tabs.select(dashboard)
            root.update()
            frame = root.nametowidget(dashboard)
            dates = next(
                widget for widget in frame.winfo_children()
                if widget.winfo_class() == "TLabelframe" and widget.cget("text") == "Chart date range"
            )
            widgets = dates.winfo_children()
            period = next(widget for widget in widgets if widget.winfo_class() == "TCombobox")
            entries = [widget for widget in widgets if widget.winfo_class() == "TEntry"]
            buttons = {widget.cget("text"): widget for widget in widgets if widget.winfo_class() == "TButton"}
            calendars = (buttons["Choose From date"], buttons["Choose To date"])
            self.assertEqual(len(entries), 2)
            for control in (*entries, *calendars):
                self.assertTrue(control.instate(["disabled"]))
            for button in calendars:
                self.assertEqual(str(button.cget("compound")), "image")
                self.assertGreaterEqual(len(button.cget("image")), 3)

            period.set("Custom")
            period.event_generate("<<ComboboxSelected>>")
            root.update()
            for control in (*entries, *calendars):
                self.assertTrue(control.instate(["!disabled"]))
            self.assertTrue(buttons["Apply"].instate(["!disabled"]))
            for entry, button, initial, expected in zip(
                entries, calendars, ("29/02/2024", "01/03/2025"), ("02/02/2024", "02/03/2025")
            ):
                entry.insert(0, initial)
                button.invoke()
                root.update()
                app.date_picker.day_buttons[2].invoke()
                self.assertEqual(entry.get(), expected)

            entries[0].delete(0, "end")
            entries[0].insert(0, "invalid")
            with patch("bp_app.display.messagebox.showerror") as error:
                calendars[0].invoke()
            error.assert_called_once()
            with patch("bp_app.dashboard.messagebox.showerror") as error:
                buttons["Apply"].invoke()
            error.assert_called_once()
            self.assertEqual(app.range_dropdown.get(), "All Readings")
            self.assertEqual(app.from_date.get(), "")
            self.assertEqual(app.to_date.get(), "")
            period.set("7 Days")
            period.event_generate("<<ComboboxSelected>>")
            root.update()
            for control in (*entries, *calendars):
                self.assertTrue(control.instate(["disabled"]))
            period.set("Custom")
            period.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(entries[1].get(), "02/03/2025")

    def test_dashboard_charts_apply_ranges_and_reload_saved_readings(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            today = date.today()
            today_at_nine = datetime.combine(today, datetime_time(9))
            older = today_at_nine - timedelta(days=9)
            rows = [
                (older.strftime("%Y-%m-%d %H:%M:%S"), 110, 70, 60, 0, 0),
                (today_at_nine.strftime("%Y-%m-%d %H:%M:%S"), 120, 80, 65, 0, 0),
                ((today_at_nine + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S"), 140, 90, 75, 0, 0),
            ]
            archive_readings(database, rows)
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.dashboard)
            root.update()
            dashboard = app.dashboard
            self.assertEqual(dashboard.target_checkbox.cget("text"), "Show personal blood pressure ranges")
            dashboard.period.set("24 Hrs")
            dashboard.period.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(dashboard.chart_data.scale, "hour")
            self.assertEqual(len(dashboard.chart_data.pulse), 1)
            self.assertEqual(dashboard.chart_data.pulse[0].bpm, 70)
            self.assertEqual(dashboard.chart_data.reading_count, 2)
            self.assertEqual(
                (dashboard.chart_data.pressure[0].systolic, dashboard.chart_data.pressure[0].diastolic),
                (130, 85),
            )
            dashboard.period.set("Custom")
            dashboard.period.event_generate("<<ComboboxSelected>>")
            dashboard.from_date.set(older.strftime("%d/%m/%Y"))
            dashboard.to_date.set(today.strftime("%d/%m/%Y"))
            dashboard.apply_button.invoke()
            self.assertEqual(dashboard.chart_data.scale, "week")
            self.assertEqual(len(dashboard.chart_data.pulse), 2)
            self.assertEqual(dashboard.chart_data.reading_count, 3)
            previous = dashboard.chart_data
            dashboard.from_date.set("not a date")
            with patch("bp_app.dashboard.messagebox.showerror") as error:
                dashboard.apply_button.invoke()
            error.assert_called_once()
            self.assertIs(dashboard.chart_data, previous)

            app.tabs.select(app.history_tab)
            root.update()
            extra = (today_at_nine.replace(hour=10).strftime("%Y-%m-%d %H:%M:%S"), 130, 85, 68, 0, 0)
            archive_readings(database, [extra])
            app.tabs.select(dashboard)
            root.update()
            self.assertEqual(len(dashboard.chart_data.pulse), 2)
            self.assertEqual(dashboard.chart_data.reading_count, 4)
            self.assertIn("Readings shown: 4 of 4", dashboard.summary_text.get())
            self.assertEqual(app.range_dropdown.get(), "All Readings")
            previous = dashboard.chart_data
            with (
                patch("bp_app.display.load_archive", side_effect=sqlite3.DatabaseError("database unavailable")),
                patch("bp_app.dashboard.messagebox.showerror") as error,
            ):
                dashboard.period.set("7 Days")
                dashboard.period.event_generate("<<ComboboxSelected>>")
                root.update()
            error.assert_called_once()
            self.assertEqual(dashboard.period.get(), "Custom")
            self.assertIs(dashboard.chart_data, previous)
            self.assertIn("out of date", dashboard.summary_text.get())
            dashboard.line_style.set("Straight Lines (Raw)")
            dashboard.line_style.event_generate("<<ComboboxSelected>>")
            self.assertIn("out of date", dashboard.summary_text.get())

    def test_dashboard_refresh_button_reloads_current_data_and_preserves_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            today = date.today()
            first = f"{today.isoformat()} 09:00:00"
            second = f"{today.isoformat()} 10:00:00"
            unassigned = f"{today.isoformat()} 11:00:00"
            archive_readings(database, [(first, 120, 80, 65, 0, 0)])
            session = create_session(database, today.isoformat(), "morning")
            assign_readings(database, session, [first])
            save_targets(database, load_targets(database), Targets(100, 140, 60, 90))
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            root.update()
            dashboard = app.dashboard
            dashboard.chart_display.set("Morning Sessions")
            dashboard.chart_display.event_generate("<<ComboboxSelected>>")
            dashboard.period.set("Custom")
            dashboard.period.event_generate("<<ComboboxSelected>>")
            dashboard.from_date.set((today - timedelta(days=1)).strftime("%d/%m/%Y"))
            dashboard.to_date.set(today.strftime("%d/%m/%Y"))
            dashboard.apply_button.invoke()
            dashboard.accessibility.set("Deuteranopia")
            dashboard.accessibility.event_generate("<<ComboboxSelected>>")
            dashboard.line_style.set("Hybrid (Raw Dots + Smooth Line)")
            dashboard.line_style.event_generate("<<ComboboxSelected>>")
            dashboard.target_checkbox.invoke()
            dashboard.from_date.set("pending edit")
            archive_readings(database, [
                (second, 130, 85, 70, 0, 0),
                (unassigned, 140, 90, 75, 0, 0),
            ])
            assign_readings(database, session, [second])
            save_targets(database, load_targets(database), Targets(105, 145, 65, 95))
            dashboard.refresh_button.invoke()
            root.update()
            self.assertEqual([point.systolic for point in dashboard.chart_data.raw], [120, 130])
            self.assertEqual(dashboard.active_custom_range, (today - timedelta(days=1), today))
            self.assertEqual(dashboard.from_date.get(), "pending edit")
            self.assertEqual(dashboard.period.get(), "Custom")
            self.assertEqual(dashboard.chart_display.get(), "Morning Sessions")
            self.assertEqual(dashboard.palette_name, "Deuteranopia")
            self.assertEqual(dashboard.line_style_name, "Hybrid (Raw Dots + Smooth Line)")
            self.assertFalse(dashboard.show_target_bands.get())
            self.assertEqual(dashboard.targets, Targets(105, 145, 65, 95))
            self.assertIn("Readings shown: 2 of 2", dashboard.summary_text.get())
            self.assertTrue(dashboard.chart.find_withtag("raw-point"))

            dashboard.chart_display.set("Individual Measurements")
            dashboard.chart_display.event_generate("<<ComboboxSelected>>")
            fourth = f"{today.isoformat()} 12:00:00"
            archive_readings(database, [(fourth, 150, 95, 80, 0, 0)])
            dashboard.refresh_button.invoke()
            self.assertEqual([point.systolic for point in dashboard.chart_data.raw], [120, 130, 140, 150])

    def test_dashboard_refresh_button_reports_load_errors_and_retries(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [(f"{date.today().isoformat()} 09:00:00", 120, 80, 65, 0, 0)])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            root.update()
            dashboard = app.dashboard
            previous = dashboard.chart_data
            with (
                patch("bp_app.display.load_archive", side_effect=sqlite3.DatabaseError("unavailable")),
                patch("bp_app.dashboard.messagebox.showerror") as error,
            ):
                dashboard.refresh_button.invoke()
            error.assert_called_once()
            self.assertIs(dashboard.chart_data, previous)
            self.assertIn("out of date", dashboard.summary_text.get())
            dashboard.refresh_button.invoke()
            self.assertFalse(dashboard.chart_error)
            self.assertIn("Readings shown: 1 of 1", dashboard.summary_text.get())

    def test_dashboard_display_modes_filter_explicit_session_assignments(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            today = date.today()
            older = today - timedelta(days=20)
            morning_a = f"{today.isoformat()} 20:00:00"
            morning_b = f"{today.isoformat()} 20:30:00"
            evening_a = f"{today.isoformat()} 09:00:00"
            unassigned = f"{today.isoformat()} 08:00:00"
            old_morning = f"{older.isoformat()} 07:00:00"
            archive_readings(database, [
                (morning_a, 110, 70, 60, 0, 0),
                (morning_b, 130, 80, 70, 0, 0),
                (evening_a, 150, 90, 85, 0, 0),
                (unassigned, 180, 110, 100, 0, 0),
                (old_morning, 115, 75, 65, 0, 0),
            ])
            morning = create_session(database, today.isoformat(), "morning")
            old_session = create_session(database, today.isoformat(), "morning")
            evening = create_session(database, today.isoformat(), "evening")
            assign_readings(database, morning, [morning_a, morning_b])
            assign_readings(database, old_session, [old_morning])
            assign_readings(database, evening, [evening_a])
            save_targets(database, load_targets(database), Targets(100, 140, 60, 90))
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            root.update()
            dashboard = app.dashboard
            self.assertEqual(dashboard.active_display_mode, "Individual Measurements")
            dashboard.line_style.set("Straight Lines (Raw)")
            dashboard.line_style.event_generate("<<ComboboxSelected>>")
            dashboard.accessibility.set("Deuteranopia")
            dashboard.accessibility.event_generate("<<ComboboxSelected>>")
            dashboard.period.set("24 Hrs")
            dashboard.period.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual((dashboard.chart_data.reading_count, dashboard.chart_data.total), (4, 5))

            dashboard.chart_display.set("Morning Sessions")
            dashboard.chart_display.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(dashboard.active_display_mode, "Morning Sessions")
            self.assertEqual((dashboard.chart_data.reading_count, dashboard.chart_data.total), (2, 3))
            self.assertEqual([point.systolic for point in dashboard.chart_data.raw], [110, 130])
            self.assertEqual([point.bpm for point in dashboard.chart_data.raw], [60, 70])
            self.assertTrue(all(
                "110/70 mmHg" in text or "130/80 mmHg" in text
                for text in dashboard.point_details.values()
            ))
            self.assertIn("Display: Morning Sessions", dashboard.summary_text.get())
            self.assertEqual(len(dashboard.chart.find_withtag("target-band")), 2)
            self.assertEqual(dashboard.palette_name, "Deuteranopia")
            self.assertEqual(dashboard.line_style_name, "Straight Lines (Raw)")
            dashboard.line_style.set("Smoothed Trend Line")
            dashboard.line_style.event_generate("<<ComboboxSelected>>")
            self.assertEqual(
                (dashboard.chart_data.pressure[0].systolic, dashboard.chart_data.pressure[0].diastolic),
                (120, 75),
            )
            self.assertEqual(dashboard.chart_data.pulse[0].bpm, 65)
            self.assertTrue(all("Average (2 readings)" in text for text in dashboard.point_details.values()))
            dashboard.line_style.set("Straight Lines (Raw)")
            dashboard.line_style.event_generate("<<ComboboxSelected>>")

            dashboard.period.set("30 Days")
            dashboard.period.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual((dashboard.chart_data.reading_count, dashboard.chart_data.total), (3, 3))
            self.assertEqual([point.systolic for point in dashboard.chart_data.pressure], [115, 120])
            self.assertEqual([point.bpm for point in dashboard.chart_data.pulse], [65, 65])
            for style in ("Straight Lines (Raw)", "Smoothed Trend Line", "Hybrid (Raw Dots + Smooth Line)"):
                dashboard.line_style.set(style)
                dashboard.line_style.event_generate("<<ComboboxSelected>>")
                self.assertIn("daily averages", dashboard.summary_text.get())
                self.assertEqual(len(dashboard.point_details), 6)
                self.assertTrue(any("Daily average (2 readings)" in text and "120/75 mmHg" in text
                                    for text in dashboard.point_details.values()))
                if style != "Straight Lines (Raw)":
                    self.assertIn("3-day moving average", dashboard.summary_text.get())
            dashboard.line_style.set("Straight Lines (Raw)")
            dashboard.line_style.event_generate("<<ComboboxSelected>>")

            dashboard.period.set("Custom")
            dashboard.period.event_generate("<<ComboboxSelected>>")
            dashboard.from_date.set(older.strftime("%d/%m/%Y"))
            dashboard.to_date.set(today.strftime("%d/%m/%Y"))
            dashboard.apply_button.invoke()
            self.assertEqual(dashboard.chart_data.reading_count, 3)
            self.assertEqual(dashboard.active_display_mode, "Morning Sessions")
            dashboard.chart_display.set("Evening Sessions")
            dashboard.chart_display.event_generate("<<ComboboxSelected>>")
            self.assertEqual([point.systolic for point in dashboard.chart_data.raw], [150])
            self.assertEqual([point.bpm for point in dashboard.chart_data.raw], [85])
            unassign_reading(database, morning, morning_a)
            assign_readings(database, evening, [morning_a])
            app.tabs.select(app.history_tab)
            root.update()
            app.tabs.select(dashboard)
            root.update()
            self.assertEqual(dashboard.chart_display.get(), "Evening Sessions")
            self.assertEqual([point.systolic for point in dashboard.chart_data.raw], [150, 110])
            dashboard.chart_display.set("Individual Measurements")
            dashboard.chart_display.event_generate("<<ComboboxSelected>>")
            self.assertEqual(dashboard.chart_data.reading_count, 5)
            self.assertIn(180, [point.systolic for point in dashboard.chart_data.raw])

    def test_dashboard_session_mode_empty_and_load_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [(f"{date.today().isoformat()} 09:00:00", 120, 80, 65, 0, 0)])
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            root.update()
            dashboard = app.dashboard
            previous = dashboard.chart_data
            with (
                patch("bp_app.display.list_session_readings", side_effect=sqlite3.DatabaseError("unavailable")),
                patch("bp_app.dashboard.messagebox.showerror") as error,
            ):
                dashboard.chart_display.set("Morning Sessions")
                dashboard.chart_display.event_generate("<<ComboboxSelected>>")
            error.assert_called_once()
            self.assertEqual(dashboard.chart_display.get(), "Individual Measurements")
            self.assertEqual(dashboard.active_display_mode, "Individual Measurements")
            self.assertIs(dashboard.chart_data, previous)
            self.assertIn("out of date", dashboard.summary_text.get())
            with patch("bp_app.dashboard.messagebox.showerror") as error:
                dashboard.chart_display.set("Unsupported")
                dashboard.chart_display.event_generate("<<ComboboxSelected>>")
            error.assert_called_once()
            self.assertEqual(dashboard.chart_display.get(), "Individual Measurements")
            dashboard.chart_display.set("Morning Sessions")
            dashboard.chart_display.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(dashboard.chart_data.reading_count, 0)
            self.assertEqual(dashboard.chart_data.total, 0)
            self.assertFalse(dashboard.point_details)
            empty_labels = [
                item for item in dashboard.chart.find_all()
                if dashboard.chart.type(item) == "text"
                and dashboard.chart.itemcget(item, "text")
                == "No readings assigned to morning sessions in this range"
            ]
            self.assertEqual(len(empty_labels), 2)
            previous = dashboard.chart_data
            with (
                patch("bp_app.display.list_session_readings", side_effect=sqlite3.DatabaseError("unavailable")),
                patch("bp_app.dashboard.messagebox.showerror") as error,
            ):
                dashboard.period.set("7 Days")
                dashboard.period.event_generate("<<ComboboxSelected>>")
            error.assert_called_once()
            self.assertEqual(dashboard.period.get(), "24 Hrs")
            self.assertEqual(dashboard.chart_display.get(), "Morning Sessions")
            self.assertIs(dashboard.chart_data, previous)

    def test_dashboard_target_bands_use_saved_settings_and_follow_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            today = date.today()
            archive_readings(database, [
                (f"{today.isoformat()} 09:00:00", 120, 80, 65, 0, 0),
                (f"{today.isoformat()} 10:00:00", 130, 85, 70, 0, 0),
            ])
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.dashboard)
            root.update()
            dashboard = app.dashboard
            self.assertTrue(dashboard.target_checkbox.instate(["disabled"]))
            self.assertTrue(dashboard.show_target_bands.get())
            self.assertIn("Settings", dashboard.target_status.get())
            self.assertFalse(dashboard.chart.find_withtag("target-band"))

            app.tabs.select(app.settings)
            root.update()
            for variable, value in zip(app.settings.values, ("100", "140", "60", "90")):
                variable.set(value)
            app.settings.save_button.invoke()
            app.tabs.select(dashboard)
            root.update()
            self.assertFalse(dashboard.target_checkbox.instate(["disabled"]))
            self.assertTrue(dashboard.show_target_bands.get())
            self.assertEqual(len(dashboard.chart.find_withtag("target-band")), 2)
            self.assertFalse(dashboard.chart.find_withtag("target-value"))
            self.assertIn("systolic 100-140", dashboard.target_status.get())
            self.assertIn("diastolic 60-90", dashboard.target_status.get())
            self.assertIn("entire date range", dashboard.target_status.get())

            palettes = {
                "Normal Vision": ("#db6a00", "#0072b2"),
                "Protanopia": ("#D55E00", "#0072B2"),
                "Deuteranopia": ("#EE6677", "#4477AA"),
                "Tritanopia": ("#D95F02", "#7570B3"),
                "Dyslexia": ("#db6a00", "#0072b2"),
            }
            for palette, colors in palettes.items():
                dashboard.accessibility.set(palette)
                dashboard.accessibility.event_generate("<<ComboboxSelected>>")
                for style in ("Straight Lines (Raw)", "Smoothed Trend Line", "Hybrid (Raw Dots + Smooth Line)"):
                    dashboard.line_style.set(style)
                    dashboard.line_style.event_generate("<<ComboboxSelected>>")
                    root.update()
                    self.assertEqual(len(dashboard.chart.find_withtag("target-band")), 2)
                    self.assertEqual(len(dashboard.chart.find_withtag("target-legend")), 2)
                    self.assertFalse(dashboard.chart.find_withtag("target-value"))
                    for name, color in zip(("systolic", "diastolic"), colors):
                        boundary = dashboard.chart.find_withtag(f"{name}-target-boundary")[0]
                        self.assertEqual(dashboard.chart.itemcget(boundary, "fill").lower(), color.lower())
                    self.assertTrue(dashboard.point_details)
            dashboard.period.set("24 Hrs")
            dashboard.period.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(len(dashboard.chart.find_withtag("target-band")), 2)
            marker = next(
                item for item in dashboard.point_details
                if "systolic-series" in dashboard.chart.gettags(item)
            )
            x1, y1, x2, y2 = dashboard.chart.coords(marker)
            dashboard.chart.event_generate("<Motion>", x=int((x1 + x2) / 2), y=int((y1 + y2) / 2))
            root.update()
            tooltip = next(
                item for item in dashboard.chart.find_withtag("point-tooltip")
                if dashboard.chart.type(item) == "text"
            )
            self.assertEqual(dashboard.chart.itemcget(tooltip, "text"), dashboard.point_details[marker])

            app.tabs.select(app.settings)
            root.update()
            app.settings.values[0].set("110")
            app.settings.save_button.invoke()
            app.tabs.select(dashboard)
            root.update()
            self.assertTrue(dashboard.show_target_bands.get())
            self.assertEqual(dashboard.targets, Targets(110, 140, 60, 90))
            self.assertIn("systolic 110-140", dashboard.target_status.get())
            self.assertFalse(dashboard.chart.find_withtag("target-value"))
            dashboard.target_checkbox.invoke()
            self.assertFalse(dashboard.chart.find_withtag("target-band"))
            self.assertFalse(dashboard.chart.find_withtag("target-value"))

    def test_dashboard_target_load_failure_removes_stale_bands(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            save_targets(database, load_targets(database), Targets(100, 140, 60, 90))
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.dashboard)
            root.update()
            dashboard = app.dashboard
            self.assertTrue(dashboard.chart.find_withtag("target-band"))
            with (
                patch("bp_app.display.load_targets", side_effect=sqlite3.DatabaseError("unavailable")),
                patch("bp_app.dashboard.messagebox.showerror") as error,
            ):
                dashboard.refresh()
            error.assert_called_once()
            self.assertTrue(dashboard.show_target_bands.get())
            self.assertTrue(dashboard.target_checkbox.instate(["disabled"]))
            self.assertFalse(dashboard.chart.find_withtag("target-band"))
            self.assertIn("Could not load ranges", dashboard.target_status.get())
            dashboard.refresh()
            self.assertFalse(dashboard.target_checkbox.instate(["disabled"]))
            self.assertTrue(dashboard.chart.find_withtag("target-band"))
            with (
                patch.object(dashboard, "load_targets", return_value=None),
                patch("bp_app.display.load_archive", side_effect=sqlite3.DatabaseError("unavailable")),
                patch("bp_app.dashboard.messagebox.showerror") as error,
            ):
                dashboard.refresh()
            error.assert_called_once()
            self.assertTrue(dashboard.show_target_bands.get())
            self.assertTrue(dashboard.target_checkbox.instate(["disabled"]))
            self.assertFalse(dashboard.chart.find_withtag("target-band"))

    def test_dashboard_hover_displays_measurement_dates_and_values_on_each_chart(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [
                ("2026-01-07 10:00:00", 140, 90, 70, 0, 0),
                ("2026-01-01 10:00:00", 100, 70, 60, 0, 0),
                ("2026-01-08 10:00:00", 125, 85, 75, 0, 0),
            ])
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.dashboard)
            root.update()
            dashboard = app.dashboard
            self.assertTrue(dashboard.show_range("Custom", (date(2026, 1, 1), date(2026, 1, 8))))
            root.update()
            chart = dashboard.chart
            first = "Date: 01/01/2026\nTime: 10:00:00\nSingle reading\nBlood pressure: 100/70 mmHg\nBpm: 60"
            last = "Date: 08/01/2026\nTime: 10:00:00\nSingle reading\nBlood pressure: 125/85 mmHg\nBpm: 75"
            for expected in (first, last):
                markers = [item for item, text in dashboard.point_details.items() if text == expected]
                self.assertEqual(len(markers), 3)
                for marker in markers:
                    x1, y1, x2, y2 = chart.coords(marker)
                    chart.event_generate("<Motion>", x=int((x1 + x2) / 2), y=int((y1 + y2) / 2))
                    root.update()
                    tooltip = [
                        item for item in chart.find_withtag("point-tooltip") if chart.type(item) == "text"
                    ]
                    self.assertEqual(len(tooltip), 1)
                    self.assertEqual(chart.itemcget(tooltip[0], "text"), expected)
                    left, top, right, bottom = chart.bbox("point-tooltip")
                    self.assertGreaterEqual(left, 0)
                    self.assertGreaterEqual(top, 0)
                    self.assertLessEqual(right, chart.winfo_width())
                    self.assertLessEqual(bottom, chart.winfo_height())
            dashboard.line_style.set("Smoothed Trend Line")
            dashboard.line_style.event_generate("<<ComboboxSelected>>")
            root.update()
            average = (
                "3-bucket moving average\nDates: 01/01/2026 - 08/01/2026\nAverage (3 readings)\n"
                "Blood pressure: 122/82 mmHg\nBpm: 68"
            )
            for series in ("systolic", "diastolic", "pulse"):
                marker = next(
                    item for item, text in dashboard.point_details.items()
                    if text == average and f"{series}-series" in chart.gettags(item)
                )
                x1, y1, x2, y2 = chart.coords(marker)
                chart.event_generate("<Motion>", x=int((x1 + x2) / 2), y=int((y1 + y2) / 2))
                root.update()
                tooltip = next(item for item in chart.find_withtag("point-tooltip") if chart.type(item) == "text")
                self.assertEqual(chart.itemcget(tooltip, "text"), average)
            chart.event_generate("<Leave>")
            root.update()
            self.assertFalse(chart.find_withtag("point-tooltip"))
            self.assertTrue(dashboard.show_range("24 Hrs"))
            self.assertFalse(chart.find_withtag("point-tooltip"))

    def test_dashboard_line_style_switching_preserves_data_and_accessibility(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            today = date.today()
            archive_readings(database, [
                (f"{today.isoformat()} 09:00:00", 120, 80, 65, 0, 0),
                (f"{today.isoformat()} 10:00:00", 180, 95, 90, 0, 0),
                (f"{today.isoformat()} 11:00:00", 130, 85, 70, 0, 0),
            ])
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.dashboard)
            root.update()
            dashboard = app.dashboard
            dashboard.period.set("24 Hrs")
            dashboard.period.event_generate("<<ComboboxSelected>>")
            dashboard.accessibility.set("Protanopia")
            dashboard.accessibility.event_generate("<<ComboboxSelected>>")
            root.update()
            data_before = dashboard.chart_data
            styles = ("Straight Lines (Raw)", "Smoothed Trend Line", "Hybrid (Raw Dots + Smooth Line)")
            self.assertEqual(tuple(dashboard.line_style.cget("values")), styles)
            self.assertEqual(dashboard.line_style.get(), styles[0])
            self.assertGreater(dashboard.line_style.winfo_width(), 100)
            for style in styles:
                dashboard.line_style.set(style)
                dashboard.line_style.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertIs(dashboard.chart_data, data_before)
                self.assertEqual(dashboard.palette_name, "Protanopia")
                chart = dashboard.chart
                diastolic = chart.find_withtag("diastolic-series")
                line = next(item for item in diastolic if chart.type(item) == "line")
                self.assertTrue(chart.itemcget(line, "dash"))
                self.assertTrue(all(
                    chart.type(item) == "rectangle" for item in diastolic if chart.type(item) != "line"
                ))
                if style == styles[1]:
                    self.assertIn("spikes may be hidden", dashboard.summary_text.get())
                    self.assertTrue(chart.find_withtag("trend-point"))
                else:
                    self.assertTrue(chart.find_withtag("raw-point"))
                    self.assertTrue(any("180/95" in text for text in dashboard.point_details.values()))
            dashboard.line_style.set("Unsupported")
            dashboard.line_style.event_generate("<<ComboboxSelected>>")
            self.assertEqual(dashboard.line_style.get(), styles[2])
            self.assertIn("Unrecognized", dashboard.accessibility_status.get())
            app.tabs.select(app.history_tab)
            root.update()
            app.tabs.select(dashboard)
            root.update()
            self.assertEqual(dashboard.line_style.get(), styles[2])

    def test_dashboard_accessibility_palettes_recolour_series_and_legends(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            today = date.today()
            archive_readings(database, [
                (f"{today.isoformat()} 09:00:00", 120, 80, 65, 0, 0),
                (f"{today.isoformat()} 10:00:00", 130, 85, 70, 0, 0),
            ])
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.dashboard)
            root.update()
            dashboard = app.dashboard
            dashboard.period.set("24 Hrs")
            dashboard.period.event_generate("<<ComboboxSelected>>")
            root.update()
            chart = dashboard.chart
            original_data = dashboard.chart_data
            descriptions = sorted(dashboard.point_details.values())
            expected = {
                "Protanopia": ("#D55E00", "#0072B2", "#000000"),
                "Deuteranopia": ("#EE6677", "#4477AA", "#228833"),
                "Tritanopia": ("#D95F02", "#7570B3", "#1B9E77"),
                "Dyslexia": ("#db6a00", "#0072b2", "#009b73"),
                "Normal Vision": ("#db6a00", "#0072b2", "#009b73"),
            }
            self.assertEqual(
                tuple(dashboard.accessibility.cget("values")),
                ("Normal Vision", "Protanopia", "Deuteranopia", "Tritanopia", "Dyslexia"),
            )
            self.assertEqual(dashboard.accessibility.get(), "Normal Vision")
            for name, colors in expected.items():
                dashboard.accessibility.set(name)
                dashboard.accessibility.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertIs(dashboard.chart_data, original_data)
                self.assertEqual(sorted(dashboard.point_details.values()), descriptions)
                for series, legend, color in zip(
                    ("systolic", "diastolic", "pulse"), ("systolic", "diastolic", "bpm"), colors
                ):
                    items = chart.find_withtag(f"{series}-series")
                    self.assertTrue(items)
                    self.assertTrue(all(chart.itemcget(item, "fill").lower() == color.lower() for item in items))
                    symbols = chart.find_withtag(f"{legend}-legend-symbol")
                    self.assertEqual(len(symbols), 2)
                    self.assertTrue(all(chart.itemcget(item, "fill").lower() == color.lower() for item in symbols))
                diastolic = chart.find_withtag("diastolic-series")
                line = next(item for item in diastolic if chart.type(item) == "line")
                markers = [item for item in diastolic if chart.type(item) != "line"]
                if name in ("Normal Vision", "Dyslexia"):
                    self.assertFalse(chart.itemcget(line, "dash"))
                    self.assertTrue(all(chart.type(item) == "oval" for item in markers))
                else:
                    self.assertTrue(chart.itemcget(line, "dash"))
                    self.assertTrue(all(chart.type(item) == "rectangle" for item in markers))
                    x1, y1, x2, y2 = chart.coords(markers[0])
                    chart.event_generate("<Motion>", x=int((x1 + x2) / 2), y=int((y1 + y2) / 2))
                    root.update()
                    tooltip = [item for item in chart.find_withtag("point-tooltip") if chart.type(item) == "text"]
                    self.assertEqual(len(tooltip), 1)
                    self.assertEqual(chart.itemcget(tooltip[0], "text"), dashboard.point_details[markers[0]])
            dashboard.accessibility.set("Protanopia")
            dashboard.accessibility.event_generate("<<ComboboxSelected>>")
            dashboard.accessibility.set("Unsupported")
            dashboard.accessibility.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(dashboard.accessibility.get(), "Protanopia")
            self.assertIn("Unrecognized", dashboard.accessibility_status.get())
            self.assertEqual(dashboard.palette_name, "Protanopia")
            app.tabs.select(app.history_tab)
            root.update()
            app.tabs.select(dashboard)
            root.update()
            self.assertEqual(dashboard.accessibility.get(), "Protanopia")
            self.assertTrue(all(
                chart.itemcget(item, "fill").lower() == "#d55e00"
                for item in chart.find_withtag("systolic-series")
            ))

    def test_dashboard_dyslexia_style_and_hover_restore_other_modes(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            timestamp = f"{date.today().isoformat()} 09:00:00"
            archive_readings(database, [(timestamp, 120, 80, 65, 0, 0)])
            root = tk.Tk()
            root.attributes("-alpha", 0.0)
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.dashboard)
            root.update()
            dashboard = app.dashboard
            chart = dashboard.chart
            original_data = dashboard.chart_data
            original_descriptions = sorted(dashboard.point_details.values())
            dashboard.accessibility.set("Dyslexia")
            dashboard.accessibility.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(chart.cget("background").lower(), "#faf8f5")
            self.assertIs(dashboard.chart_data, original_data)
            self.assertEqual(sorted(dashboard.point_details.values()), original_descriptions)
            texts = [item for item in chart.find_all() if chart.type(item) == "text"]
            self.assertTrue(texts)
            self.assertTrue(all(chart.itemcget(item, "fill").lower() == "#333333" for item in texts))
            grid = chart.find_withtag("chart-grid")
            self.assertTrue(grid)
            self.assertTrue(all(chart.itemcget(item, "fill").lower() == "#d1d5db" for item in grid))
            axes = chart.find_withtag("chart-axis")
            self.assertTrue(axes)
            for item in axes:
                color_option = "outline" if chart.type(item) == "rectangle" else "fill"
                self.assertEqual(chart.itemcget(item, color_option).lower(), "#333333")
            marker = next(iter(dashboard.point_details))
            x1, y1, x2, y2 = chart.coords(marker)
            chart.event_generate("<Motion>", x=int((x1 + x2) / 2), y=int((y1 + y2) / 2))
            root.update()
            tooltip = chart.find_withtag("point-tooltip")
            self.assertEqual(len(tooltip), 2)
            for item in tooltip:
                if chart.type(item) == "text":
                    self.assertEqual(chart.itemcget(item, "fill").lower(), "#333333")
                    self.assertEqual(chart.itemcget(item, "text"), dashboard.point_details[marker])
                else:
                    self.assertEqual(chart.itemcget(item, "fill").lower(), "#fff4e5")
                    self.assertEqual(chart.itemcget(item, "outline").lower(), "#333333")
            root.geometry("1100x720")
            root.update()
            self.assertEqual(chart.cget("background").lower(), "#faf8f5")
            app.tabs.select(app.history_tab)
            root.update()
            app.tabs.select(dashboard)
            root.update()
            self.assertEqual(dashboard.accessibility.get(), "Dyslexia")
            self.assertEqual(chart.cget("background").lower(), "#faf8f5")
            dashboard.accessibility.set("Protanopia")
            dashboard.accessibility.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(chart.cget("background"), "white")
            self.assertTrue(all(
                chart.itemcget(item, "fill").lower() == "#e5e5e5" for item in chart.find_withtag("chart-grid")
            ))
            dashboard.accessibility.set("Normal Vision")
            dashboard.accessibility.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(chart.cget("background"), "white")

    def test_history_displays_saved_readings_and_selected_flags(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [
                ("2026-01-01 10:00:00", "120", "80", "70", "0", "1"),
                ("2026-01-02 11:30:00", "130", "85", "65", "1", "0"),
            ])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.history_tab)
            root.update()
            self.assertEqual(app.tabs.tab(app.tabs.select(), "text"), "Measurement History")
            self.assertEqual(str(app.range_dropdown.cget("state")), "readonly")
            self.assertEqual(str(app.sort_dropdown.cget("state")), "readonly")
            self.assertEqual(str(app.note_entry.cget("state")), "disabled")
            self.assertEqual(
                tuple(app.table.cget("displaycolumns")),
                ("datetime", "sys", "dia", "bpm", "movement_status", "heartbeat_status"),
            )
            history = root.nametowidget(app.tabs.select())
            widgets = [history]
            for widget in widgets:
                widgets.extend(widget.winfo_children())
            buttons = {widget.cget("text") for widget in widgets if widget.winfo_class() == "TButton"}
            self.assertTrue(buttons.isdisjoint({"First", "Previous", "Next", "Last"}))
            self.assertTrue(any(widget.winfo_class() == "TScrollbar" for widget in widgets))
            first, second = app.table.get_children()
            self.assertEqual(
                app.table.item(first, "values"),
                ("02/01/2026 11:30:00", "130", "85", "65", "1", "0", "Movement detected", ""),
            )
            self.assertEqual(
                app.table.item(second, "values"),
                ("01/01/2026 10:00:00", "120", "80", "70", "0", "1", "", "Irregular heartbeat noted"),
            )
            app.table.selection_set(first)
            root.update()
            self.assertIn("130/85 mmHg", app.selected_details.get())
            self.assertIn("Movement flag: 1", app.selected_details.get())
            self.assertIn("Irregular heartbeat flag: 0", app.selected_details.get())
            self.assertTrue(any(app.tabs.tab(tab, "text") == "Device Settings" for tab in app.tabs.tabs()))

    def test_history_shows_both_and_unrecognized_device_flags(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [
                ("2025-12-31 10:00:00", "119", "79", "69", "0", "0"),
                ("2026-01-01 10:00:00", "120", "80", "70", "1", "1"),
                ("2026-01-02 10:00:00", "121", "81", "71", "2", "-1"),
            ])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            root.update()
            unknown, both, neither = app.table.get_children()
            self.assertEqual(
                app.table.item(unknown, "values")[4:],
                ("2", "-1", "Unrecognized flag (2)", "Unrecognized flag (-1)"),
            )
            self.assertEqual(
                app.table.item(both, "values")[4:],
                ("1", "1", "Movement detected", "Irregular heartbeat noted"),
            )
            self.assertEqual(app.table.item(neither, "values")[6:], ("", ""))
            app.table.selection_set(unknown)
            root.update()
            self.assertIn("Movement flag: 2", app.selected_details.get())
            self.assertIn("Irregular heartbeat flag: -1", app.selected_details.get())
            self.assertEqual(load_archive(database)[-1][4:], (2, -1))

    def test_measurement_note_save_cancel_and_confirmed_delete(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [
                ("2026-01-01 10:00:00", "120", "80", "70", "0", "0"),
            ])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.table.selection_set(app.table.get_children()[0])
            root.update()
            self.assertEqual(str(app.note_entry.cget("state")), "normal")
            app.note_entry.insert("1.0", "First note")
            root.update()
            app.note_save_button.invoke()
            root.update()
            self.assertEqual(load_note(database, "2026-01-01 10:00:00").text, "First note")
            app.note_entry.delete("1.0", "end")
            app.note_entry.insert("1.0", "Edited note")
            root.update()
            app.note_save_button.invoke()
            self.assertEqual(load_note(database, "2026-01-01 10:00:00").text, "Edited note")
            app.note_entry.insert("end", " unsaved")
            root.update()
            app.note_cancel_button.invoke()
            root.update()
            self.assertEqual(app.note_entry.get("1.0", "end-1c"), "Edited note")
            with patch("bp_app.display.messagebox.askyesno", return_value=False):
                app.note_delete_button.invoke()
            self.assertEqual(load_note(database, "2026-01-01 10:00:00").text, "Edited note")
            with patch("bp_app.display.messagebox.askyesno", return_value=True):
                app.note_delete_button.invoke()
            self.assertEqual(load_note(database, "2026-01-01 10:00:00").text, "")
            self.assertEqual(len(load_archive(database)), 1)

    def test_unsaved_notes_are_protected_on_selection_filter_tab_and_close(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [
                ("2026-01-01 10:00:00", "120", "80", "70", "0", "0"),
                ("2026-01-02 10:00:00", "121", "81", "71", "0", "0"),
            ])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.tabs.select(app.history_tab)
            root.update()
            first, second = app.table.get_children()
            app.table.selection_set(first)
            root.update()
            app.note_entry.insert("1.0", "Unsaved note")
            root.update()
            with patch("bp_app.display.messagebox.askyesnocancel", return_value=None):
                app.table.selection_set(second)
                root.update()
                self.assertEqual(app.table.selection(), (first,))
                app.sort_dropdown.set("Oldest first")
                app.sort_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(app.sort_dropdown.get(), "Newest first")
                history = app.tabs.select()
                transfer = next(tab for tab in app.tabs.tabs() if app.tabs.tab(tab, "text") == "Device Settings")
                app.tabs.select(transfer)
                root.update()
                self.assertEqual(app.tabs.select(), history)
                dashboard = next(tab for tab in app.tabs.tabs() if app.tabs.tab(tab, "text") == "Dashboard")
                app.tabs.select(dashboard)
                root.update()
                self.assertEqual(app.tabs.select(), history)
                app.close()
                self.assertTrue(root.winfo_exists())
            self.assertEqual(app.note_entry.get("1.0", "end-1c"), "Unsaved note")
            with patch("bp_app.display.messagebox.askyesnocancel", return_value=True):
                app.table.selection_set(second)
                root.update()
            self.assertEqual(app.table.selection(), (second,))
            self.assertEqual(load_note(database, "2026-01-02 10:00:00").text, "Unsaved note")

    def test_note_conflict_keeps_unsaved_text_and_cancel_reloads(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            timestamp = "2026-01-01 10:00:00"
            archive_readings(database, [(timestamp, "120", "80", "70", "0", "0")])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.table.selection_set(app.table.get_children()[0])
            root.update()
            app.note_entry.insert("1.0", "My unsaved text")
            root.update()
            save_note(database, load_note(database, timestamp), "Another window")
            with patch("bp_app.display.messagebox.showerror") as error:
                app.note_save_button.invoke()
            error.assert_called_once()
            self.assertEqual(app.note_entry.get("1.0", "end-1c"), "My unsaved text")
            self.assertEqual(load_note(database, timestamp).text, "Another window")
            app.note_cancel_button.invoke()
            root.update()
            self.assertEqual(app.note_entry.get("1.0", "end-1c"), "Another window")

    def test_note_save_errors_keep_unsaved_text(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            timestamp = "2026-01-01 10:00:00"
            archive_readings(database, [(timestamp, "120", "80", "70", "0", "0")])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.table.selection_set(app.table.get_children()[0])
            root.update()
            app.note_entry.insert("1.0", "   ")
            root.update()
            with patch("bp_app.display.messagebox.showerror") as error:
                app.note_save_button.invoke()
            error.assert_called_once()
            self.assertEqual(app.note_entry.get("1.0", "end-1c"), "   ")
            app.note_entry.delete("1.0", "end")
            app.note_entry.insert("1.0", "Keep this text")
            root.update()
            with (
                patch("bp_app.display.save_note", side_effect=sqlite3.DatabaseError("disk error")),
                patch("bp_app.display.messagebox.showerror") as error,
            ):
                app.note_save_button.invoke()
            error.assert_called_once()
            self.assertEqual(app.note_entry.get("1.0", "end-1c"), "Keep this text")
            self.assertEqual(load_note(database, timestamp).text, "")

    def test_note_load_failure_keeps_previous_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [
                ("2026-01-01 10:00:00", "120", "80", "70", "0", "0"),
                ("2026-01-02 10:00:00", "121", "81", "71", "0", "0"),
            ])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            first, second = app.table.get_children()
            app.table.selection_set(first)
            root.update()
            with (
                patch("bp_app.display.load_note", side_effect=sqlite3.DatabaseError("disk error")),
                patch("bp_app.display.messagebox.showerror") as error,
            ):
                app.table.selection_set(second)
                root.update()
            error.assert_called_once()
            self.assertEqual(app.table.selection(), (first,))
            self.assertIn("121/81 mmHg", app.selected_details.get())

    def test_transfer_refresh_waits_for_unsaved_note(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            first = ("2026-01-01 10:00:00", "120", "80", "70", "0", "0")
            second = ("2026-01-02 10:00:00", "121", "81", "71", "0", "0")
            archive_readings(database, [first])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            app.table.selection_set(app.table.get_children()[0])
            root.update()
            app.note_entry.insert("1.0", "Unsaved note")
            root.update()
            rows, added, duplicates, conflicts = archive_readings(database, [second])
            app.results.put(((rows, added, duplicates, conflicts), None))
            app.busy = True
            app.check_download()
            self.assertEqual(len(app.table.get_children()), 1)
            self.assertEqual(app.note_entry.get("1.0", "end-1c"), "Unsaved note")
            self.assertIn("History will refresh", app.status.get())
            app.note_cancel_button.invoke()
            root.update()
            self.assertEqual(len(app.table.get_children()), 2)

    def test_sort_order_combines_with_selected_date_range(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            timestamps = [
                "2025-12-30 20:00:00", "2026-01-01 09:00:00",
                "2026-01-01 18:00:00", "2026-01-02 00:00:00",
            ]
            archive_readings(database, [(timestamp, "120", "80", "70", "0", "0") for timestamp in timestamps])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            with patch("bp_app.display.date") as clock:
                clock.today.return_value = date(2026, 1, 1)
                app = ReadingDisplay(root, data, data, database)
                root.update()
                self.assertEqual(tuple(app.sort_dropdown.cget("values")), ("Newest first", "Oldest first"))
                self.assertEqual(app.sort_dropdown.get(), "Newest first")

                def displayed_dates():
                    return [app.table.item(item, "values")[0] for item in app.table.get_children()]

                self.assertEqual(displayed_dates(), [
                    "02/01/2026 00:00:00", "01/01/2026 18:00:00",
                    "01/01/2026 09:00:00", "30/12/2025 20:00:00",
                ])
                app.sort_dropdown.set("Oldest first")
                app.sort_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(displayed_dates(), [
                    "30/12/2025 20:00:00", "01/01/2026 09:00:00",
                    "01/01/2026 18:00:00", "02/01/2026 00:00:00",
                ])
                app.range_dropdown.set("1 day")
                app.range_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(app.sort_dropdown.get(), "Oldest first")
                self.assertEqual(displayed_dates(), ["01/01/2026 09:00:00", "01/01/2026 18:00:00"])
                app.sort_dropdown.set("Newest first")
                app.sort_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(app.range_dropdown.get(), "1 day")
                self.assertEqual(displayed_dates(), ["01/01/2026 18:00:00", "01/01/2026 09:00:00"])

    def test_sort_failure_preserves_previous_order_and_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [
                ("2026-01-01 10:00:00", "120", "80", "70", "0", "0"),
                ("2026-01-02 10:00:00", "121", "81", "71", "0", "0"),
            ])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            root.update()
            before = app.table.get_children()
            with (
                patch("bp_app.display.load_archive", side_effect=sqlite3.DatabaseError("database unavailable")),
                patch("bp_app.display.messagebox.showerror") as error,
            ):
                app.sort_dropdown.set("Oldest first")
                app.sort_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
            error.assert_called_once()
            self.assertEqual(app.sort_dropdown.get(), "Newest first")
            self.assertEqual(app.table.get_children(), before)

    def test_measurement_ranges_include_calendar_day_boundaries(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            timestamps = [
                "2025-12-02 23:59:59", "2025-12-03 00:00:00",
                "2025-12-25 23:59:59", "2025-12-26 00:00:00",
                "2025-12-31 23:59:59", "2026-01-01 00:00:00",
                "2026-01-01 23:59:59", "2026-01-02 00:00:00",
            ]
            archive_readings(database, [(timestamp, "120", "80", "70", "0", "0") for timestamp in timestamps])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            with patch("bp_app.display.date") as clock:
                clock.today.return_value = date(2026, 1, 1)
                app = ReadingDisplay(root, data, data, database)
                root.update()
                self.assertEqual(
                    tuple(app.range_dropdown.cget("values")),
                    ("1 day", "7 Days", "30 Days", "Custom", "All Readings"),
                )
                self.assertEqual(app.range_dropdown.get(), "All Readings")
                for selection, expected in (
                    ("1 day", ["01/01/2026 23:59:59", "01/01/2026 00:00:00"]),
                    ("7 Days", [
                        "01/01/2026 23:59:59", "01/01/2026 00:00:00",
                        "31/12/2025 23:59:59", "26/12/2025 00:00:00",
                    ]),
                    ("30 Days", [
                        "01/01/2026 23:59:59", "01/01/2026 00:00:00",
                        "31/12/2025 23:59:59", "26/12/2025 00:00:00",
                        "25/12/2025 23:59:59", "03/12/2025 00:00:00",
                    ]),
                    ("All Readings", [
                        "02/01/2026 00:00:00", "01/01/2026 23:59:59",
                        "01/01/2026 00:00:00", "31/12/2025 23:59:59",
                        "26/12/2025 00:00:00", "25/12/2025 23:59:59",
                        "03/12/2025 00:00:00", "02/12/2025 23:59:59",
                    ]),
                ):
                    with self.subTest(selection=selection):
                        app.range_dropdown.set(selection)
                        app.range_dropdown.event_generate("<<ComboboxSelected>>")
                        root.update()
                        displayed = [app.table.item(item, "values")[0] for item in app.table.get_children()]
                        self.assertEqual(displayed, expected)
                        self.assertIn(f"{len(expected)} of 8 saved readings", app.status.get())
                archive_readings(database, [("2026-01-01 12:00:00", "121", "81", "71", "0", "0")])
                app.range_dropdown.set("1 day")
                app.range_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(len(app.table.get_children()), 3)
                self.assertIn("3 of 9 saved readings", app.status.get())

    def test_pending_custom_range_and_database_failure_preserve_previous_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [("2026-01-01 10:00:00", "120", "80", "70", "0", "0")])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            with patch("bp_app.display.date") as clock:
                clock.today.return_value = date(2026, 1, 1)
                app = ReadingDisplay(root, data, data, database)
                root.update()
                app.range_dropdown.set("7 Days")
                app.range_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                before = app.table.get_children()
                app.range_dropdown.set("Custom")
                app.range_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(app.range_dropdown.get(), "Custom")
                self.assertEqual(app.selected_range, "7 Days")
                self.assertEqual(app.active_range_text.get(), "Active: 7 Days")
                self.assertEqual(str(app.from_entry.cget("state")), "normal")
                self.assertEqual(app.table.get_children(), before)
                with (
                    patch("bp_app.display.load_archive", side_effect=sqlite3.DatabaseError("database unavailable")),
                    patch("bp_app.display.messagebox.showerror") as error,
                ):
                    app.range_dropdown.set("30 Days")
                    app.range_dropdown.event_generate("<<ComboboxSelected>>")
                    root.update()
                error.assert_called_once()
                self.assertEqual(app.range_dropdown.get(), "7 Days")
                self.assertEqual(str(app.from_entry.cget("state")), "disabled")
                self.assertEqual(app.table.get_children(), before)

    def test_custom_range_is_inclusive_and_preserves_sorting(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            timestamps = [
                "2025-12-31 23:59:59", "2026-01-01 00:00:00",
                "2026-01-01 12:00:00", "2026-01-02 23:59:59",
                "2026-01-03 00:00:00",
            ]
            archive_readings(database, [(timestamp, "120", "80", "70", "0", "0") for timestamp in timestamps])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            with patch("bp_app.display.date") as clock:
                clock.today.return_value = date(2026, 1, 1)
                app = ReadingDisplay(root, data, data, database)
                root.update()
                self.assertEqual(str(app.from_entry.cget("state")), "disabled")
                app.range_dropdown.set("Custom")
                app.range_dropdown.event_generate("<<ComboboxSelected>>")
                app.sort_dropdown.set("Oldest first")
                app.sort_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                app.from_date.set("01/01/2026")
                app.to_date.set("02/01/2026")
                app.apply_button.invoke()
                root.update()
                self.assertEqual(app.selected_range, "Custom")
                self.assertEqual(app.active_range_text.get(), "Active: 01/01/2026 - 02/01/2026")
                self.assertEqual(
                    [app.table.item(item, "values")[0] for item in app.table.get_children()],
                    ["01/01/2026 00:00:00", "01/01/2026 12:00:00", "02/01/2026 23:59:59"],
                )
                self.assertIn("3 of 5 saved readings", app.status.get())
                app.from_date.set("03/01/2026")
                app.to_date.set("02/01/2026")
                before = app.table.get_children()
                with patch("bp_app.display.messagebox.showerror") as error:
                    app.apply_button.invoke()
                error.assert_called_once()
                self.assertEqual(app.table.get_children(), before)
                self.assertEqual(app.active_range_text.get(), "Active: 01/01/2026 - 02/01/2026")
                app.to_date.set("03/01/2026")
                app.sort_dropdown.set("Newest first")
                app.sort_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(
                    [app.table.item(item, "values")[0] for item in app.table.get_children()],
                    ["02/01/2026 23:59:59", "01/01/2026 12:00:00", "01/01/2026 00:00:00"],
                )
                self.assertEqual(app.active_range_text.get(), "Active: 01/01/2026 - 02/01/2026")
                app.apply_button.invoke()
                root.update()
                self.assertEqual(len(app.table.get_children()), 1)
                app.from_date.set("04/01/2026")
                app.to_date.set("05/01/2026")
                app.apply_button.invoke()
                root.update()
                self.assertEqual(len(app.table.get_children()), 0)
                app.range_dropdown.set("All Readings")
                app.range_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                self.assertEqual(len(app.table.get_children()), 5)
                self.assertEqual(str(app.apply_button.cget("state")), "disabled")
                self.assertEqual(app.sort_dropdown.get(), "Newest first")

    def test_invalid_custom_dates_do_not_change_the_active_filter(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            archive_readings(database, [("2026-01-01 10:00:00", "120", "80", "70", "0", "0")])
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, database)
            root.update()
            app.range_dropdown.set("Custom")
            app.range_dropdown.event_generate("<<ComboboxSelected>>")
            root.update()
            before = app.table.get_children()
            for start, end in (
                ("", "01/01/2026"),
                ("1/01/2026", "01/01/2026"),
                ("29/02/2025", "01/03/2025"),
                ("01-01-2026", "02/01/2026"),
                ("02/01/2026", "01/01/2026"),
            ):
                with self.subTest(start=start, end=end), patch("bp_app.display.messagebox.showerror") as error:
                    app.from_date.set(start)
                    app.to_date.set(end)
                    app.apply_button.invoke()
                    error.assert_called_once()
                    self.assertEqual(app.selected_range, "All Readings")
                    self.assertEqual(app.active_range_text.get(), "Active: All Readings")
                    self.assertEqual(app.table.get_children(), before)
            app.from_date.set("01/01/2026")
            app.to_date.set("01/01/2026")
            with (
                patch("bp_app.display.load_archive", side_effect=sqlite3.DatabaseError("database unavailable")),
                patch("bp_app.display.messagebox.showerror") as error,
            ):
                app.apply_button.invoke()
            error.assert_called_once()
            self.assertEqual(app.selected_range, "All Readings")
            self.assertEqual(app.active_range_text.get(), "Active: All Readings")
            self.assertEqual(app.table.get_children(), before)
            app.apply_button.invoke()
            self.assertEqual(app.selected_range, "Custom")

    def test_calendar_pickers_set_each_date_and_handle_leap_years(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            app = ReadingDisplay(root, data, data, data / "readings.sqlite3")
            root.update()
            labels = {
                widget.cget("text"): widget
                for widget in app.from_entry.master.winfo_children()
                if widget.winfo_class() == "TLabel"
            }
            controls = (
                labels["From (DD/MM/YYYY):"], app.from_entry, app.from_calendar_button,
                labels["To (DD/MM/YYYY):"], app.to_entry, app.to_calendar_button, app.apply_button,
            )
            for left, right in zip(controls, controls[1:]):
                self.assertEqual(right.winfo_x() - left.winfo_x() - left.winfo_width(), 8)
            for button in (app.from_calendar_button, app.to_calendar_button):
                self.assertEqual(str(button.cget("compound")), "image")
                self.assertGreaterEqual(len(button.cget("image")), 3)
                self.assertEqual(str(button.cget("state")), "disabled")
            app.range_dropdown.set("Custom")
            app.range_dropdown.event_generate("<<ComboboxSelected>>")
            root.update()
            app.from_date.set("29/02/2024")
            app.from_calendar_button.invoke()
            root.update()
            picker = app.date_picker
            self.assertEqual((picker.year, picker.month), (2024, 2))
            self.assertIn(29, picker.day_buttons)
            picker.next_button.invoke()
            self.assertEqual((picker.year, picker.month), (2024, 3))
            picker.day_buttons[2].invoke()
            self.assertEqual(app.from_date.get(), "02/03/2024")
            self.assertFalse(hasattr(picker, "year_value"))
            self.assertIsNone(picker.on_select)
            app.to_date.set("01/03/2025")
            app.to_calendar_button.invoke()
            root.update()
            picker = app.date_picker
            picker.previous_button.invoke()
            self.assertEqual((picker.year, picker.month), (2025, 2))
            self.assertNotIn(29, picker.day_buttons)
            picker.year_value.set("2024")
            picker.show_month()
            picker.day_buttons[29].invoke()
            self.assertEqual(app.to_date.get(), "29/02/2024")
            app.to_calendar_button.invoke()
            root.update()
            picker = app.date_picker
            picker.cancel_button.invoke()
            self.assertEqual(app.to_date.get(), "29/02/2024")
            app.to_calendar_button.invoke()
            root.update()
            picker = app.date_picker
            picker.year_value.set("1")
            picker.month_dropdown.current(0)
            picker.show_month()
            self.assertEqual(str(picker.previous_button.cget("state")), "disabled")
            picker.day_buttons[1].invoke()
            self.assertEqual(app.to_date.get(), "01/01/0001")
            app.from_date.set("not a date")
            with patch("bp_app.display.messagebox.showerror") as error:
                app.from_calendar_button.invoke()
            error.assert_called_once()
            self.assertEqual(app.from_date.get(), "not a date")

    def test_transfer_refresh_uses_applied_custom_dates(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            readings = [
                ("2026-01-01 10:00:00", "120", "80", "70", "0", "0"),
                ("2026-01-02 10:00:00", "121", "81", "71", "0", "0"),
            ]

            def download(*_args):
                gc.collect()
                return readings

            with (
                patch("bp_app.service.download_readings", side_effect=download),
                patch("sys.unraisablehook") as unraisable,
            ):
                app = ReadingDisplay(root, data, data, database)
                root.update()
                app.address.set("11:22:33:44:55:66")
                app.range_dropdown.set("Custom")
                app.range_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                app.from_date.set("01/01/2026")
                app.to_date.set("01/01/2026")
                app.apply_button.invoke()
                for _ in range(3):
                    app.from_calendar_button.invoke()
                    root.update()
                    app.date_picker.cancel_button.invoke()
                app.from_date.set("02/01/2026")
                app.to_date.set("02/01/2026")
                app.download_button.invoke()
                deadline = time.monotonic() + 5
                while app.busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.01)
                self.assertFalse(app.busy, "Transfer did not finish")
                self.assertEqual(app.active_range_text.get(), "Active: 01/01/2026 - 01/01/2026")
                self.assertEqual(
                    [app.table.item(item, "values")[0] for item in app.table.get_children()],
                    ["01/01/2026 10:00:00"],
                )
                self.assertEqual(len(load_archive(database)), 2)
                unraisable.assert_not_called()

    def test_transfer_refresh_preserves_active_range(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            database = data / "readings.sqlite3"
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            readings = [
                ("2025-12-01 10:00:00", "120", "80", "70", "0", "0"),
                ("2026-01-01 10:00:00", "121", "81", "71", "0", "0"),
                ("2026-01-01 12:00:00", "122", "82", "72", "0", "0"),
            ]
            with (
                patch("bp_app.display.date") as clock,
                patch("bp_app.service.download_readings", return_value=readings),
            ):
                clock.today.return_value = date(2026, 1, 1)
                app = ReadingDisplay(root, data, data, database)
                root.update()
                app.address.set("11:22:33:44:55:66")
                app.range_dropdown.set("1 day")
                app.range_dropdown.event_generate("<<ComboboxSelected>>")
                app.sort_dropdown.set("Oldest first")
                app.sort_dropdown.event_generate("<<ComboboxSelected>>")
                root.update()
                app.download_button.invoke()
                deadline = time.monotonic() + 5
                while app.busy and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.01)
                self.assertFalse(app.busy, "Transfer did not finish")
                self.assertEqual(app.range_dropdown.get(), "1 day")
                self.assertEqual(app.sort_dropdown.get(), "Oldest first")
                self.assertEqual(
                    [app.table.item(item, "values")[0] for item in app.table.get_children()],
                    ["01/01/2026 10:00:00", "01/01/2026 12:00:00"],
                )
                self.assertIn("2 of 3 saved readings", app.status.get())
                self.assertIn("Added: 3", app.status.get())
                self.assertEqual(len(load_archive(database)), 3)

    def test_invalid_saved_timestamp_is_reported_without_partial_display(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(root.destroy)
            rows = [
                ("invalid", 120, 80, 70, 0, 0),
                ("2026-01-02 11:30:00", 130, 85, 65, 1, 0),
            ]
            with (
                patch("bp_app.display.load_archive", return_value=rows),
                patch("bp_app.display.messagebox.showerror") as error,
            ):
                app = ReadingDisplay(root, data, data, data / "readings.sqlite3")
            self.assertEqual(app.table.get_children(), ())
            self.assertEqual(app.status.get(), "Could not load the readings database.")
            self.assertEqual(error.call_args.args[0], "Could not load readings")


if __name__ == "__main__":
    unittest.main()
