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
            self.assertEqual(tuple(app.table.cget("displaycolumns")), ("datetime", "sys", "dia", "bpm"))
            first, second = app.table.get_children()
            self.assertEqual(app.table.item(first, "values"), ("02/01/2026 11:30:00", "130", "85", "65", "1", "0"))
            self.assertEqual(app.table.item(second, "values")[0], "01/01/2026 10:00:00")
            app.table.selection_set(first)
            root.update()
            self.assertIn("130/85 mmHg", app.selected_details.get())
            self.assertIn("Movement flag: 1", app.selected_details.get())
            self.assertIn("Irregular heartbeat flag: 0", app.selected_details.get())
            self.assertTrue(any(app.tabs.tab(tab, "text") == "Device Transfer" for tab in app.tabs.tabs()))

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

    def test_custom_range_and_database_failure_preserve_previous_selection(self):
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
                with patch("bp_app.display.messagebox.showinfo") as info:
                    app.range_dropdown.set("Custom")
                    app.range_dropdown.event_generate("<<ComboboxSelected>>")
                    root.update()
                info.assert_called_once()
                self.assertEqual(app.range_dropdown.get(), "7 Days")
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
                self.assertEqual(app.table.get_children(), before)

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
