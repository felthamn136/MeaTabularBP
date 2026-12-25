import gc
import sqlite3
import tempfile
import time
import tkinter as tk
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from bp_app.display import ReadingDisplay
from bp_app.storage import archive_readings


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.data = Path(self.folder.name)
        self.database = self.data / "readings.sqlite3"
        self.root = tk.Tk()
        self.root.attributes("-alpha", 0.0)
        self.addCleanup(self.root.destroy)

    def open_app(self):
        self.app = ReadingDisplay(self.root, self.data, self.data, self.database)
        self.root.update()
        return self.app

    def statistics_values(self):
        return {
            group: [variable.get() for variable, _unit in values]
            for group, values in self.app.statistics.values.items()
        }

    def test_dashboard_button_opens_statistics_with_whole_number_values(self):
        archive_readings(self.database, [
            ("2025-01-01 09:00:00", 120, 80, 60, 0, 0),
            ("2026-01-01 10:00:00", 121, 83, 63, 0, 0),
        ])
        app = self.open_app()
        self.assertEqual(app.tabs.tab(app.statistics, "state"), "normal")
        app.dashboard.statistics_button.invoke()
        self.root.update()
        self.assertEqual(app.tabs.select(), str(app.statistics))
        self.assertEqual(app.statistics.period_text.get(), "Selected period: All measurements")
        self.assertEqual(app.statistics.count_text.get(), "Measurements included: 2")
        self.assertEqual(self.statistics_values(), {
            "Averages": ["121 mmHg", "82 mmHg", "62 bpm"],
            "Minimums": ["120 mmHg", "80 mmHg", "60 bpm"],
            "Maximums": ["121 mmHg", "83 mmHg", "63 bpm"],
        })

    def test_history_filter_including_pending_custom_and_empty_period(self):
        archive_readings(self.database, [
            ("2025-12-25 23:59:59", 100, 60, 50, 0, 0),
            ("2025-12-26 00:00:00", 110, 70, 60, 0, 0),
            ("2026-01-01 23:59:59", 120, 80, 70, 0, 0),
            ("2026-01-02 00:00:00", 130, 90, 80, 0, 0),
        ])
        with patch("bp_app.display.date") as clock:
            clock.today.return_value = date(2026, 1, 1)
            app = self.open_app()
            app.tabs.select(app.history_tab)
            self.root.update()
            app.range_dropdown.set("7 Days")
            app.range_dropdown.event_generate("<<ComboboxSelected>>")
            self.root.update()
            app.range_dropdown.set("Custom")
            app.range_dropdown.event_generate("<<ComboboxSelected>>")
            app.from_date.set("01/01/2026")
            app.to_date.set("02/01/2026")
            app.tabs.select(app.statistics)
            self.root.update()
            self.assertEqual(app.statistics.period_text.get(), "Selected period: 7 Days")
            self.assertEqual(app.statistics.count_text.get(), "Measurements included: 2")
            self.assertEqual(self.statistics_values()["Averages"], ["115 mmHg", "75 mmHg", "65 bpm"])

            app.tabs.select(app.history_tab)
            self.root.update()
            app.apply_button.invoke()
            app.tabs.select(app.statistics)
            self.root.update()
            self.assertEqual(app.statistics.period_text.get(), "Selected period: 01/01/2026 - 02/01/2026")
            self.assertEqual(app.statistics.count_text.get(), "Measurements included: 2")
            self.assertEqual(self.statistics_values()["Maximums"], ["130 mmHg", "90 mmHg", "80 bpm"])

            app.tabs.select(app.history_tab)
            self.root.update()
            app.from_date.set("03/01/2026")
            app.to_date.set("03/01/2026")
            app.apply_button.invoke()
            app.tabs.select(app.statistics)
            self.root.update()
            self.assertEqual(app.statistics.count_text.get(), "Measurements included: 0")
            self.assertTrue(all(value == "-" for group in self.statistics_values().values() for value in group))

    def test_database_failure_clears_stale_results_and_retries(self):
        archive_readings(self.database, [("2026-01-01 09:00:00", 120, 80, 65, 0, 0)])
        app = self.open_app()
        app.tabs.select(app.statistics)
        self.root.update()
        app.tabs.select(app.dashboard)
        self.root.update()
        with (
            patch("bp_app.display.load_archive", side_effect=sqlite3.DatabaseError("unavailable")),
            patch("bp_app.statistics_view.messagebox.showerror") as error,
        ):
            app.tabs.select(app.statistics)
            self.root.update()
        error.assert_called_once()
        self.assertEqual(app.statistics.count_text.get(), "Measurements included: unavailable")
        self.assertTrue(all(value == "-" for group in self.statistics_values().values() for value in group))
        app.tabs.select(app.dashboard)
        self.root.update()
        app.tabs.select(app.statistics)
        self.root.update()
        self.assertEqual(app.statistics.count_text.get(), "Measurements included: 1")
        self.assertEqual(self.statistics_values()["Averages"], ["120 mmHg", "80 mmHg", "65 bpm"])

    def test_successful_transfer_refreshes_visible_statistics(self):
        app = self.open_app()
        app.address.set("11:22:33:44:55:66")
        reading = (f"{date.today().isoformat()} 09:00:00", 125, 85, 65, 0, 0)
        with patch("bp_app.service.download_readings", return_value=[reading]):
            app.download_button.invoke()
            app.tabs.select(app.statistics)
            deadline = time.monotonic() + 5
            while app.busy and time.monotonic() < deadline:
                self.root.update()
                time.sleep(0.01)
            self.root.update()
        self.assertFalse(app.busy)
        self.assertEqual(app.statistics.count_text.get(), "Measurements included: 1")
        self.assertEqual(self.statistics_values()["Averages"], ["125 mmHg", "85 mmHg", "65 bpm"])
