import gc
import sqlite3
import tempfile
import time
import tkinter as tk
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from bp_app.display import ReadingDisplay
from bp_app.statistics_chart import chart_position, range_position, reading_position
from bp_app.storage import archive_readings
from bp_app.targets import Targets, load_targets, save_targets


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
            self.assertEqual(len(app.statistics.chart.readings), 2)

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
            self.assertEqual(app.statistics.chart.readings, ())
            self.assertEqual(app.statistics.readings_table.get_children(), ())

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
        self.assertEqual(app.statistics.chart.readings, ())
        self.assertEqual(app.statistics.readings_table.get_children(), ())
        self.assertIn("unavailable", app.statistics.range_note.get())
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

    def test_general_reference_boundaries_and_mixed_readings(self):
        for systolic, diastolic, expected in (
            (89, 70, "Low"), (110, 59, "Low"), (90, 60, "Reference"),
            (119, 79, "Reference"), (120, 79, "Above ref."), (119, 80, "Above ref."),
            (134, 84, "Above ref."), (135, 84, "Home high"), (134, 85, "Home high"),
            (89, 80, "Mixed"), (120, 59, "Mixed"), (89, 86, "Mixed"), (135, 59, "Mixed"),
        ):
            with self.subTest(systolic=systolic, diastolic=diastolic):
                self.assertEqual(range_position(systolic, diastolic), expected)
        self.assertEqual(reading_position(89, 80), "Low+raised")
        self.assertEqual(reading_position(89, 86), "Low+high")
        self.assertEqual(reading_position(120, 0), "Check")
        self.assertEqual(reading_position(70, 90), "Check")

    def test_chart_blocks_match_blood_pressure_uk_guide(self):
        for systolic, diastolic, expected in (
            (89, 59, "Low"), (89, 60, "Reference"), (90, 59, "Reference"),
            (119, 79, "Reference"), (120, 79, "Above ref."), (119, 80, "Above ref."),
            (135, 84, "Above ref."), (139, 89, "Above ref."),
            (140, 89, "High"), (139, 90, "High"),
        ):
            with self.subTest(systolic=systolic, diastolic=diastolic):
                self.assertEqual(chart_position(systolic, diastolic), expected)

    def test_snapshot_uses_latest_four_and_plots_exact_coordinates(self):
        archive_readings(self.database, [
            ("2026-01-01 09:00:00", 110, 70, 60, 0, 0),
            ("2026-01-02 09:00:00", 115, 75, 62, 0, 0),
            ("2026-12-20 09:00:00", 152, 94, 74, 0, 0),
            ("2026-12-22 09:00:00", 143, 88, 72, 0, 0),
            ("2026-12-24 09:00:00", 135, 84, 70, 0, 0),
            ("2026-12-26 09:00:00", 126, 78, 68, 0, 0),
        ])
        save_targets(self.database, load_targets(self.database), Targets(90, 130, 60, 85))
        app = self.open_app()
        app.tabs.select(app.statistics)
        self.root.update()
        view = app.statistics
        self.assertEqual(view.count_text.get(), "Measurements included: 6")
        self.assertIn("showing 4 of 6", view.snapshot_text.get())
        self.assertEqual([reading[0] for reading in view.chart.readings], [
            datetime(2026, 12, 20, 9), datetime(2026, 12, 22, 9),
            datetime(2026, 12, 24, 9), datetime(2026, 12, 26, 9),
        ])
        rows = [view.readings_table.item(item, "values") for item in view.readings_table.get_children()]
        self.assertEqual([row[2:] for row in rows], [
            ("152 / 94", "Home high"), ("143 / 88", "Home high"),
            ("135 / 84", "Home high"), ("126 / 78", "Above ref."),
        ])
        self.assertEqual(len(view.chart.find_withtag("progression")), 3)
        self.assertEqual(len(view.chart.find_withtag("latest")), 1)
        xmin, xmax, ymin, ymax = view.chart.axes
        left, top, right, bottom = view.chart.plot_bounds
        for index, (_, systolic, diastolic, _) in enumerate(view.chart.readings, start=1):
            x0, y0, x1, y1 = view.chart.coords(view.chart.find_withtag(f"point-{index}")[0])
            self.assertAlmostEqual((x0 + x1) / 2, left + (diastolic - xmin) * (right - left) / (xmax - xmin))
            self.assertAlmostEqual((y0 + y1) / 2, bottom - (systolic - ymin) * (bottom - top) / (ymax - ymin))

    def test_reference_zones_do_not_depend_on_saved_personal_ranges(self):
        archive_readings(self.database, [("2026-01-01 09:00:00", 120, 80, 65, 0, 0)])
        app = self.open_app()
        app.tabs.select(app.statistics)
        self.root.update()
        view = app.statistics
        row = view.readings_table.get_children()[0]
        self.assertEqual(view.readings_table.item(row, "values")[-1], "Above ref.")
        self.assertIn("135/85", view.range_note.get())
        self.assertTrue(view.chart.find_withtag("zone"))
        save_targets(self.database, load_targets(self.database), Targets(100, 110, 70, 90))
        with patch("bp_app.display.load_targets", side_effect=sqlite3.DatabaseError("unavailable")):
            self.assertTrue(view.refresh())
        self.root.update()
        row = view.readings_table.get_children()[0]
        self.assertEqual(view.readings_table.item(row, "values")[-1], "Above ref.")

    def test_chart_zones_match_reference_blocks(self):
        archive_readings(self.database, [("2026-01-01 09:00:00", 120, 80, 65, 0, 0)])
        targets = Targets(90, 130, 60, 85)
        save_targets(self.database, load_targets(self.database), targets)
        app = self.open_app()
        app.tabs.select(app.statistics)
        self.root.update()
        chart = app.statistics.chart
        readings = tuple((datetime(2026, 1, index), systolic, diastolic, 70) for index, (systolic, diastolic)
                         in enumerate(((85, 50), (85, 70), (110, 50), (110, 70),
                                       (130, 70), (135, 84), (145, 85), (110, 95)), start=1))
        chart.set_data(readings)
        for index, (_, systolic, diastolic, _) in enumerate(readings, start=1):
            x0, y0, x1, y1 = chart.coords(chart.find_withtag(f"point-{index}")[0])
            zones = [item for item in chart.find_overlapping((x0 + x1) / 2, (y0 + y1) / 2,
                                                             (x0 + x1) / 2, (y0 + y1) / 2)
                     if "zone" in chart.gettags(item)]
            self.assertEqual(len(zones), 1)
            self.assertIn(chart_position(systolic, diastolic), chart.gettags(zones[0]))

    def test_table_flags_low_and_home_high_outside_matching_chart_colours(self):
        archive_readings(self.database, [
            ("2026-01-01 09:00:00", 85, 70, 65, 0, 0),
            ("2026-01-02 09:00:00", 135, 84, 65, 0, 0),
        ])
        app = self.open_app()
        app.tabs.select(app.statistics)
        self.root.update()
        view = app.statistics
        rows = [view.readings_table.item(item, "values") for item in view.readings_table.get_children()]
        self.assertEqual([row[-1] for row in rows], ["Low", "Home high"])
        self.assertEqual([chart_position(reading[1], reading[2]) for reading in view.chart.readings],
                         ["Reference", "Above ref."])
        self.assertIn("outside purple", view.range_note.get())
        self.assertIn("135/85", view.range_note.get())

    def test_reference_colours_and_labels_are_visible_without_covering_readings(self):
        app = self.open_app()
        self.root.geometry("1280x720")
        app.tabs.select(app.statistics)
        self.root.update()
        chart = app.statistics.chart
        self.assertEqual(chart.axes, (40, 100, 70, 190))
        left, top, right, bottom = chart.plot_bounds
        self.assertAlmostEqual((right - left) / (bottom - top), 0.86)
        expected = {
            "Low": "#c2acf0", "Reference": "#8fd2a1",
            "Above ref.": "#f6e783", "High": "#ef9da8",
        }
        for zone, colour in expected.items():
            rectangles = chart.find_withtag(zone)
            self.assertTrue(rectangles, zone)
            self.assertTrue(all(chart.itemcget(item, "fill") == colour for item in rectangles))
        labels = [chart.itemcget(item, "text") for item in chart.find_withtag("zone-label")]
        self.assertCountEqual(labels, expected)

        chart.set_data(((datetime(2026, 1, 1), 105, 70, 70),))
        labels = [chart.itemcget(item, "text") for item in chart.find_withtag("zone-label")]
        self.assertNotIn("Reference", labels)

    def test_outliers_and_same_minute_readings_remain_visible(self):
        archive_readings(self.database, [
            ("2026-01-01 09:00:01", 300, 20, 70, 0, 0),
            ("2026-01-01 09:00:59", 70, 200, 70, 0, 0),
        ])
        app = self.open_app()
        app.tabs.select(app.statistics)
        self.root.update()
        chart = app.statistics.chart
        left, top, right, bottom = chart.plot_bounds
        for index in (1, 2):
            x0, y0, x1, y1 = chart.coords(chart.find_withtag(f"point-{index}")[0])
            self.assertGreaterEqual((x0 + x1) / 2, left)
            self.assertLessEqual((x0 + x1) / 2, right)
            self.assertGreaterEqual((y0 + y1) / 2, top)
            self.assertLessEqual((y0 + y1) / 2, bottom)
        table = app.statistics.readings_table
        timestamps = [table.item(item, "values")[1] for item in table.get_children()]
        self.assertEqual(timestamps, ["01/01/26 09:00:01", "01/01/26 09:00:59"])

    def test_snapshot_and_details_fit_in_both_themes(self):
        archive_readings(self.database, [
            ("2026-12-20 09:00:00", 152, 94, 74, 0, 0),
            ("2026-12-22 09:00:00", 143, 88, 72, 0, 0),
            ("2026-12-24 09:00:00", 135, 59, 70, 0, 0),
            ("2026-12-26 09:00:00", 89, 80, 68, 0, 0),
        ])
        save_targets(self.database, load_targets(self.database), Targets(90, 130, 60, 85))
        app = self.open_app()
        app.tabs.select(app.statistics)
        view = app.statistics
        view.period_text.set("Selected period: 01/01/2026 - 31/12/2026")
        for dark in (False, True):
            if app.settings.dark_mode.get() != dark:
                app.settings.dark_mode_button.invoke()
            for geometry in ("1280x720", "800x600"):
                with self.subTest(dark=dark, geometry=geometry):
                    self.root.geometry(geometry)
                    self.root.update()
                    self.assertGreaterEqual(view.chart.winfo_width(), 150)
                    self.assertGreaterEqual(view.chart.winfo_height(), 180)
                    self.assertEqual(len(view.chart.find_withtag("point")), 4)
                    widgets = [view]
                    for widget in widgets:
                        widgets.extend(widget.winfo_children())
                    for widget in widgets:
                        if not widget.winfo_ismapped():
                            continue
                        if widget.winfo_class() in ("TLabel", "Label"):
                            self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth(), str(widget))
                        self.assertGreaterEqual(widget.winfo_height(), widget.winfo_reqheight(), str(widget))
                        self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(),
                                             view.winfo_rootx() + view.winfo_width(), str(widget))
                        self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                             view.winfo_rooty() + view.winfo_height(), str(widget))
                    table = view.readings_table
                    for column in table["columns"]:
                        texts = [table.heading(column, "text")]
                        texts.extend(table.set(item, column) for item in table.get_children())
                        for text in texts:
                            width = self.root.tk.call("font", "measure", "TkDefaultFont", text)
                            self.assertGreaterEqual(table.column(column, "width"), int(width) + 4)
