import gc
import subprocess
import sqlite3
import sys
import tempfile
import time
import tkinter as tk
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from bp_app.notes import load_note, save_note
from bp_app.service import transfer_readings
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

    def test_startup_reports_relocation_errors(self):
        with (
            patch("sys.argv", ["bp_test_display.py"]),
            patch("bp_test_display.tk.Tk") as root,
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
                transfer_tab = next(tab for tab in app.tabs.tabs() if app.tabs.tab(tab, "text") == "Device Transfer")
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
            self.assertTrue(any(app.tabs.tab(tab, "text") == "Device Transfer" for tab in app.tabs.tabs()))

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
                transfer = next(tab for tab in app.tabs.tabs() if app.tabs.tab(tab, "text") == "Device Transfer")
                app.tabs.select(transfer)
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
