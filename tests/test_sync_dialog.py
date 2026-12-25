import gc
import json
import sqlite3
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from bp_app.display import ReadingDisplay, describe_transfer_error
from bp_app.storage import archive_readings, load_archive
from bp_app.sync_log import sync_log_path


class SyncDialogTests(unittest.TestCase):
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
        self.root.geometry("1000x700+100+100")
        self.root.update()

    def open_dialog(self):
        self.app.dashboard.sync_button.invoke()
        self.root.update()
        return self.app.sync_dialog

    def wait_for_transfer(self):
        deadline = time.monotonic() + 5
        while self.app.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(self.app.busy, "Transfer did not finish")
        self.root.update()

    def test_dashboard_opens_one_centered_dialog_without_starting_transfer(self):
        with patch("bp_app.service.download_readings") as download:
            dialog = self.open_dialog()
            self.assertIsNotNone(dialog)
            self.assertTrue(dialog.winfo_viewable())
            self.assertEqual(str(dialog.progress.cget("mode")), "determinate")
            self.assertFalse(dialog.in_progress)
            self.assertTrue(dialog.start_button.instate(["!disabled"]))
            self.assertIn("monitor", dialog.status.get())
            self.assertLessEqual(abs(
                (dialog.winfo_rootx() + dialog.winfo_width() / 2)
                - (self.root.winfo_rootx() + self.root.winfo_width() / 2)
            ), 15)
            self.assertLessEqual(abs(
                (dialog.winfo_rooty() + dialog.winfo_height() / 2)
                - (self.root.winfo_rooty() + self.root.winfo_height() / 2)
            ), 15)
            self.app.dashboard.sync_button.invoke()
            self.assertIs(self.app.sync_dialog, dialog)
            download.assert_not_called()
            dialog.close_button.invoke()
            self.assertIsNone(self.app.sync_dialog)

    def test_sync_shows_activity_blocks_duplicates_and_refreshes_dashboard(self):
        started = threading.Event()
        release = threading.Event()
        self.addCleanup(release.set)
        reading = (f"{date.today().isoformat()} 09:00:00", 120, 80, 65, 0, 0)

        def download(*_args):
            started.set()
            if not release.wait(5):
                raise RuntimeError("Test transfer timed out")
            return [reading]

        with patch("bp_app.service.download_readings", side_effect=download) as mock_download:
            dialog = self.open_dialog()
            dialog.start_button.invoke()
            self.assertTrue(started.wait(2))
            self.root.update()
            self.assertTrue(self.app.busy)
            self.assertTrue(dialog.in_progress)
            self.assertEqual(str(dialog.progress.cget("mode")), "determinate")
            value = float(dialog.progress.cget("value"))
            self.assertEqual(value, 1)
            time.sleep(0.06)
            self.root.update()
            self.assertEqual(float(dialog.progress.cget("value")), value)
            self.assertTrue(dialog.start_button.instate(["disabled"]))
            self.assertTrue(self.app.dashboard.sync_button.instate(["disabled"]))
            self.assertTrue(self.app.download_button.instate(["disabled"]))
            with patch("bp_app.display.messagebox.showinfo") as info:
                dialog.close()
                self.app.start_download()
            self.assertEqual(info.call_count, 2)
            self.assertTrue(dialog.winfo_exists())
            mock_download.assert_called_once()
            release.set()
            self.wait_for_transfer()

        self.assertFalse(dialog.in_progress)
        self.assertEqual(str(dialog.progress.cget("mode")), "determinate")
        self.assertEqual(float(dialog.progress.cget("value")), 4)
        self.assertIn("Synchronisation complete!", dialog.status.get())
        self.assertIn("Added: 1", dialog.status.get())
        self.assertTrue(dialog.start_button.instate(["!disabled"]))
        self.assertEqual(self.app.dashboard.chart_data.reading_count, 1)
        self.assertEqual(len(self.app.table.get_children()), 1)
        self.assertEqual(len(load_archive(self.database)), 1)

    def test_progress_advances_when_transfer_stages_complete(self):
        download_started = threading.Event()
        download_release = threading.Event()
        archive_started = threading.Event()
        archive_release = threading.Event()
        self.addCleanup(download_release.set)
        self.addCleanup(archive_release.set)
        reading = (f"{date.today().isoformat()} 09:00:00", 120, 80, 65, 0, 0)
        refresh_values = []
        original_show_rows = self.app.show_rows

        def download(*_args):
            download_started.set()
            if not download_release.wait(5):
                raise RuntimeError("Test download timed out")
            return [reading]

        def archive(database, rows):
            archive_started.set()
            if not archive_release.wait(5):
                raise RuntimeError("Test archive timed out")
            return archive_readings(database, rows)

        def show_rows(rows):
            refresh_values.append(float(dialog.progress.cget("value")))
            return original_show_rows(rows)

        with (
            patch("bp_app.service.download_readings", side_effect=download),
            patch("bp_app.service.archive_readings", side_effect=archive),
            patch.object(self.app, "show_rows", side_effect=show_rows),
        ):
            dialog = self.open_dialog()
            dialog.start_button.invoke()
            self.assertTrue(download_started.wait(2))
            self.assertEqual(float(dialog.progress.cget("value")), 1)
            download_release.set()
            self.assertTrue(archive_started.wait(2))
            deadline = time.monotonic() + 2
            while float(dialog.progress.cget("value")) != 2 and time.monotonic() < deadline:
                self.root.update()
                time.sleep(0.01)
            self.assertEqual(float(dialog.progress.cget("value")), 2)
            self.assertIn("Saving", dialog.status.get())
            archive_release.set()
            self.wait_for_transfer()
        self.assertEqual(refresh_values, [3])
        self.assertEqual(float(dialog.progress.cget("value")), 4)
        self.assertIn("Synchronisation complete!", dialog.status.get())

    def test_save_failure_never_shows_a_complete_progress_bar(self):
        reading = (f"{date.today().isoformat()} 10:00:00", 120, 80, 65, 0, 0)
        with (
            patch("bp_app.service.download_readings", return_value=[reading]),
            patch("bp_app.service.archive_readings", side_effect=sqlite3.DatabaseError("Save failed")),
        ):
            dialog = self.open_dialog()
            dialog.start_button.invoke()
            self.wait_for_transfer()
        self.assertEqual(self.app.sync_error_dialog.details, "Save failed")
        self.assertIn("could not be saved", self.app.sync_error_dialog.message)
        self.assertEqual(float(dialog.progress.cget("value")), 0)
        self.assertIn("failed", dialog.status.get())
        entry = json.loads(sync_log_path(self.database).read_text(encoding="utf-8").strip())
        self.assertEqual((entry["stage"], entry["error_type"]), ("saving", "DatabaseError"))
        self.assertNotIn("Save failed", json.dumps(entry))

    def test_missing_transfer_settings_are_reported_without_starting(self):
        self.app.folder.set("")
        with (
            patch("bp_app.service.download_readings") as download,
        ):
            dialog = self.open_dialog()
            dialog.start_button.invoke()
        self.assertIn("Device Transfer", self.app.sync_error_dialog.message)
        self.assertFalse(self.app.busy)
        self.assertFalse(dialog.in_progress)
        download.assert_not_called()

    def test_saved_readings_are_reported_when_history_refresh_fails(self):
        reading = (f"{date.today().isoformat()} 10:00:00", 120, 80, 65, 0, 0)
        with (
            patch("bp_app.service.download_readings", return_value=[reading]),
            patch.object(self.app, "show_rows", side_effect=ValueError("History unavailable")),
        ):
            dialog = self.open_dialog()
            dialog.start_button.invoke()
            self.wait_for_transfer()
        self.assertIn("readings were saved", self.app.sync_error_dialog.message)
        self.assertEqual(self.app.sync_error_dialog.details, "History unavailable")
        self.assertIn("Synchronisation complete!", dialog.status.get())
        self.assertIn("history could not be refreshed", dialog.status.get())
        self.assertEqual(len(load_archive(self.database)), 1)

    def test_failure_is_reported_and_retry_can_succeed(self):
        reading = (f"{date.today().isoformat()} 10:00:00", 120, 80, 65, 0, 0)
        with (
            patch("bp_app.service.download_readings", side_effect=[RuntimeError("Monitor unavailable"), [reading]]),
        ):
            dialog = self.open_dialog()
            dialog.start_button.invoke()
            self.wait_for_transfer()
            self.assertIn("failed", dialog.status.get())
            self.assertEqual(self.app.sync_error_dialog.details, "Monitor unavailable")
            self.assertEqual(float(dialog.progress.cget("value")), 0)
            self.assertTrue(dialog.start_button.instate(["!disabled"]))
            self.assertTrue(self.app.dashboard.sync_button.instate(["!disabled"]))
            self.app.sync_error_dialog.close_button.invoke()
            dialog.start_button.invoke()
            self.wait_for_transfer()
            self.assertIn("Synchronisation complete!", dialog.status.get())
            self.assertEqual(len(load_archive(self.database)), 1)

    def test_device_failure_window_is_centered_and_log_is_accessible(self):
        technical = "Omblepy failed (exit 1): BleakDeviceNotFoundError: private device identifier"
        with patch("bp_app.service.download_readings", side_effect=RuntimeError(technical)):
            dialog = self.open_dialog()
            dialog.start_button.invoke()
            self.wait_for_transfer()
        error = self.app.sync_error_dialog
        self.assertIn("monitor could not be found", error.message)
        self.assertEqual(error.details, technical)
        self.assertLessEqual(abs(
            (error.winfo_rootx() + error.winfo_width() / 2)
            - (self.root.winfo_rootx() + self.root.winfo_width() / 2)
        ), 15)
        self.assertLessEqual(abs(
            (error.winfo_rooty() + error.winfo_height() / 2)
            - (self.root.winfo_rooty() + self.root.winfo_height() / 2)
        ), 15)
        self.assertFalse(error.details_frame.winfo_manager())
        error.details_button.invoke()
        self.root.update()
        self.assertTrue(error.details_frame.winfo_manager())
        self.assertLessEqual(abs(
            (error.winfo_rooty() + error.winfo_height() / 2)
            - (self.root.winfo_rooty() + self.root.winfo_height() / 2)
        ), 15)
        error.log_button.invoke()
        self.root.update()
        log_dialog = self.app.sync_log_dialog
        self.assertTrue(log_dialog.winfo_viewable())
        entry = json.loads(sync_log_path(self.database).read_text(encoding="utf-8").strip())
        self.assertEqual((entry["stage"], entry["error_type"], entry["worker_exit_code"]), ("reading", "RuntimeError", 1))
        self.assertNotIn("private device identifier", json.dumps(entry))
        self.assertEqual(json.loads(log_dialog.output.get("1.0", "end-1c")), entry)
        log_dialog.close_button.invoke()
        self.assertIsNone(self.app.sync_log_dialog)
        self.assertEqual(error.grab_current(), error)
        error.close_button.invoke()
        self.assertIsNone(self.app.sync_error_dialog)
        dialog.log_button.invoke()
        self.root.update()
        self.assertTrue(self.app.sync_log_dialog.winfo_viewable())

    def test_error_log_write_failure_is_reported_without_hiding_original_error(self):
        with (
            patch("bp_app.service.download_readings", side_effect=subprocess.TimeoutExpired("worker", 90)),
            patch("bp_app.display.append_sync_error", side_effect=OSError("Log unavailable")),
        ):
            dialog = self.open_dialog()
            dialog.start_button.invoke()
            self.wait_for_transfer()
        error = self.app.sync_error_dialog
        self.assertIn("timed out", error.message)
        self.assertIn("error log could not be written: Log unavailable", error.message)
        self.assertIn("90 seconds", error.details)

    def test_friendly_reasons_distinguish_known_and_unknown_failures(self):
        self.assertIn("timed out", describe_transfer_error(subprocess.TimeoutExpired("worker", 90), "reading"))
        self.assertIn("Bluetooth address", describe_transfer_error(RuntimeError("not a valid mac address or UUID"), "reading"))
        self.assertIn("component", describe_transfer_error(RuntimeError("ModuleNotFoundError: missing"), "reading"))
        self.assertIn("file", describe_transfer_error(FileNotFoundError("missing"), "reading"))
        self.assertIn("permission", describe_transfer_error(PermissionError("denied"), "reading"))
        self.assertIn("could not be read", describe_transfer_error(ValueError("invalid CSV"), "reading"))
        unknown = describe_transfer_error(RuntimeError("unrecognised failure"), "reading")
        self.assertIn("could not be synchronised", unknown)
        self.assertNotIn("could not be found", unknown)

    def test_error_log_is_available_after_reopening_the_app(self):
        self.app.folder.set("")
        dialog = self.open_dialog()
        dialog.start_button.invoke()
        self.app.sync_error_dialog.close_button.invoke()
        dialog.close_button.invoke()
        next_root = tk.Tk()
        next_root.attributes("-alpha", 0.0)
        self.addCleanup(next_root.destroy)
        next_app = ReadingDisplay(next_root, self.data, self.data, self.database)
        next_root.update()
        next_app.dashboard.sync_button.invoke()
        next_app.sync_dialog.log_button.invoke()
        entry = json.loads(next_app.sync_log_dialog.output.get("1.0", "end-1c"))
        self.assertEqual((entry["stage"], entry["error_type"]), ("configuration", "ValueError"))

    def test_device_transfer_tab_failure_also_opens_centered_error(self):
        transfer = next(tab for tab in self.app.tabs.tabs() if self.app.tabs.tab(tab, "text") == "Device Transfer")
        self.app.tabs.select(transfer)
        self.root.update()
        with patch("bp_app.service.download_readings", side_effect=subprocess.TimeoutExpired("worker", 90)):
            self.app.download_button.invoke()
            self.wait_for_transfer()
        error = self.app.sync_error_dialog
        self.assertIsNone(self.app.sync_dialog)
        self.assertIn("timed out", error.message)
        self.assertLessEqual(abs(
            (error.winfo_rootx() + error.winfo_width() / 2)
            - (self.root.winfo_rootx() + self.root.winfo_width() / 2)
        ), 15)
        self.assertLessEqual(abs(
            (error.winfo_rooty() + error.winfo_height() / 2)
            - (self.root.winfo_rooty() + self.root.winfo_height() / 2)
        ), 15)
        error.log_button.invoke()
        self.root.update()
        self.assertIn("TimeoutExpired", self.app.sync_log_dialog.output.get("1.0", "end-1c"))

    def test_conflicts_are_reported_without_replacing_saved_readings(self):
        timestamp = f"{date.today().isoformat()} 09:00:00"
        original = (timestamp, 120, 80, 65, 0, 0)
        archive_readings(self.database, [original])
        readings = [original, (timestamp, 150, 100, 90, 0, 0)]
        with (
            patch("bp_app.service.download_readings", return_value=readings),
            patch("bp_app.display.messagebox.showwarning") as warning,
        ):
            dialog = self.open_dialog()
            dialog.start_button.invoke()
            self.wait_for_transfer()
        self.assertIn("Added: 0; already stored: 1", dialog.status.get())
        self.assertIn("1 conflicting timestamp(s) were skipped", dialog.status.get())
        warning.assert_called_once()
        self.assertEqual(load_archive(self.database), [original])

    def test_unsaved_note_defers_history_refresh_but_reports_success(self):
        first = (f"{date.today().isoformat()} 08:00:00", 120, 80, 65, 0, 0)
        second = (f"{date.today().isoformat()} 09:00:00", 130, 85, 70, 0, 0)
        archive_readings(self.database, [first])
        self.app.refresh_history()
        started = threading.Event()
        release = threading.Event()
        self.addCleanup(release.set)

        def download(*_args):
            started.set()
            if not release.wait(5):
                raise RuntimeError("Test transfer timed out")
            return [second]

        with patch("bp_app.service.download_readings", side_effect=download):
            dialog = self.open_dialog()
            dialog.start_button.invoke()
            self.assertTrue(started.wait(2))
            self.app.tabs.select(self.app.history_tab)
            self.root.update()
            self.app.table.selection_set(self.app.table.get_children()[0])
            self.root.update()
            self.app.note_entry.insert("1.0", "Unsaved note")
            self.root.update()
            release.set()
            self.wait_for_transfer()
        self.assertIn("History will refresh", dialog.status.get())
        self.assertEqual(self.app.note_entry.get("1.0", "end-1c"), "Unsaved note")
        self.assertEqual(len(self.app.table.get_children()), 1)
        self.app.note_cancel_button.invoke()
        self.root.update()
        self.assertEqual(len(self.app.table.get_children()), 2)
