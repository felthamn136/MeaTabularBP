import unittest
import tkinter as tk
from datetime import date

from bp_app.chart_data import (
    build_chart_data, build_trend_points, chart_range, chart_ticks, daily_average_data, value_axis_ticks,
)
from bp_app.dashboard import DASHBOARD_NORMAL_PALETTE, draw_charts, draw_dashboard_chart
from bp_app.targets import Targets


def reading(timestamp, systolic, diastolic, bpm):
    return (timestamp, systolic, diastolic, bpm, 0, 0)


class ChartDataTests(unittest.TestCase):
    def test_hourly_pressure_and_pulse_average_with_single_reading(self):
        rows = [
            reading("2026-12-25 09:00:00", 120, 80, 60),
            reading("2026-12-25 09:30:00", 140, 90, 75),
            reading("2026-12-25 10:00:00", 115, 70, 65),
            reading("2026-12-24 23:59:59", 180, 110, 90),
        ]
        data = build_chart_data(rows, "1 day", today=date(2026, 12, 25))
        self.assertEqual(data.scale, "hour")
        self.assertEqual([(point.systolic, point.diastolic) for point in data.pressure], [(130, 85), (115, 70)])
        self.assertEqual([point.bpm for point in data.pulse], [67.5, 65])
        self.assertEqual(data.reading_count, 3)
        self.assertEqual([point.timestamp for point in data.pulse], [point.timestamp for point in data.pressure])
        self.assertEqual(
            [label for _, label in chart_ticks(data)],
            [f"{hour:02d}:00" for hour in range(24)] + ["24:00"],
        )

    def test_daily_boundaries_and_empty_days(self):
        rows = [
            reading("2026-12-18 23:59:59", 100, 60, 50),
            reading("2026-12-19 00:00:00", 120, 80, 60),
            reading("2026-12-25 23:59:59", 140, 90, 70),
            reading("2026-12-26 00:00:00", 150, 100, 80),
        ]
        data = build_chart_data(rows, "7 Days", today=date(2026, 12, 25))
        self.assertEqual((data.start, data.end, data.scale), (date(2026, 12, 19), date(2026, 12, 25), "day"))
        self.assertEqual(len(data.pressure), 2)
        self.assertEqual(len(data.pulse), 2)
        labels = [label for _, label in chart_ticks(data)]
        self.assertEqual(len(labels), 14)
        self.assertEqual(labels[:2], ["Sat AM", "Sat PM"])
        self.assertEqual(labels[-2:], ["Fri AM", "Fri PM"])

    def test_thirty_days_groups_measurements_by_day(self):
        rows = [
            reading("2026-11-26 10:00:00", 100, 60, 50),
            reading("2026-11-26 11:00:00", 120, 70, 60),
            reading("2026-12-02 10:00:00", 140, 80, 60),
            reading("2026-12-03 10:00:00", 150, 90, 70),
            reading("2026-12-25 10:00:00", 160, 100, 80),
            reading("2026-11-25 23:59:59", 220, 110, 100),
        ]
        data = build_chart_data(rows, "30 Days", today=date(2026, 12, 25))
        self.assertEqual(data.scale, "day")
        self.assertEqual([(point.systolic, point.diastolic) for point in data.pressure], [
            (110, 65), (140, 80), (150, 90), (160, 100),
        ])
        self.assertEqual([point.bpm for point in data.pulse], [55, 60, 70, 80])
        self.assertEqual([point.reading_count for point in data.pressure], [2, 1, 1, 1])
        self.assertEqual(data.reading_count, 5)
        self.assertEqual([label for _, label in chart_ticks(data)], [f"Day {day}" for day in range(1, 31)])
        custom = build_chart_data(rows, "Custom", (date(2026, 11, 26), date(2026, 12, 25)))
        self.assertEqual(custom.scale, "week")
        self.assertFalse(custom.daily_averages)
        self.assertEqual(len(custom.raw), 5)

    def test_thirty_day_trend_weights_readings_and_does_not_skip_empty_days(self):
        rows = [
            reading("2026-12-22 09:00:00", 100, 60, 50),
            reading("2026-12-24 09:00:00", 120, 80, 60),
            reading("2026-12-24 10:00:00", 140, 90, 80),
            reading("2026-12-25 09:00:00", 160, 100, 100),
        ]
        data = build_chart_data(rows, "30 Days", today=date(2026, 12, 25))
        pressure, pulse = build_trend_points(data)
        self.assertEqual([point.reading_count for point in pressure], [1, 3, 3])
        self.assertEqual([point.systolic for point in pressure], [100, 140, 140])
        self.assertEqual([point.bpm for point in pulse], [50, 80, 80])

    def test_all_readings_is_last_twelve_calendar_months(self):
        rows = [
            reading("2025-12-31 23:59:59", 100, 60, 50),
            reading("2026-01-01 00:00:00", 120, 70, 60),
            reading("2026-01-31 10:00:00", 140, 90, 80),
            reading("2026-12-25 10:00:00", 150, 95, 70),
            reading("2026-12-26 00:00:00", 160, 100, 90),
        ]
        data = build_chart_data(rows, "All Readings", today=date(2026, 12, 25))
        self.assertEqual((data.start, data.end, data.scale), (date(2026, 1, 1), date(2026, 12, 25), "month"))
        self.assertEqual([(point.systolic, point.diastolic) for point in data.pressure], [(130, 80), (150, 95)])
        self.assertEqual([point.bpm for point in data.pulse], [70, 70])
        self.assertEqual(data.reading_count, 3)
        self.assertLessEqual(len(chart_ticks(data)), 7)
        self.assertEqual(chart_ticks(data)[-1][1], "Dec 2026")

    def test_custom_range_can_show_older_readings(self):
        rows = [
            reading("2025-12-25 23:59:59", 100, 60, 50),
            reading("2025-12-26 00:00:00", 120, 70, 60),
            reading("2026-12-25 23:59:59", 140, 90, 80),
            reading("2026-12-26 00:00:00", 160, 100, 90),
        ]
        custom = build_chart_data(rows, "Custom", (date(2025, 12, 25), date(2026, 12, 25)))
        self.assertEqual([point.systolic for point in custom.raw], [100, 120, 140])

    def test_value_ticks_are_rounded_evenly_and_cover_extremes(self):
        for values in ((74, 134), (65,), (0, 250), (9223372036854775807,), ()):
            with self.subTest(values=values):
                ticks = value_axis_ticks(values, 4)
                self.assertGreaterEqual(len(ticks), 2)
                self.assertTrue(all(b - a == ticks[1] - ticks[0] for a, b in zip(ticks, ticks[1:])))
                if values:
                    self.assertLess(ticks[0], min(values))
                    self.assertGreater(ticks[-1], max(values))
                step = ticks[1] - ticks[0]
                self.assertIn(str(step)[0], ("1", "2", "5"))

    def test_date_ticks_handle_leap_days_and_last_supported_date(self):
        data = build_chart_data([], "Custom", (date(2024, 2, 1), date(2024, 2, 29)))
        self.assertEqual(chart_ticks(data)[-1][1], "29/02")
        data = build_chart_data([], "Custom", (date.max, date.max))
        self.assertEqual(chart_ticks(data)[-1][1], "24:00")

    def test_custom_scale_and_inclusive_range(self):
        start = date(2024, 2, 1)
        for days, expected in ((1, "hour"), (7, "day"), (8, "week"), (30, "week"), (31, "month")):
            end = date.fromordinal(start.toordinal() + days - 1)
            self.assertEqual(chart_range("Custom", date(2026, 1, 1), (start, end))[2], expected)
        rows = [
            reading("2024-02-01 00:00:00", 120, 80, 60),
            reading("2024-02-29 23:59:59", 140, 90, 70),
            reading("2024-03-01 00:00:00", 160, 100, 80),
        ]
        data = build_chart_data(rows, "Custom", (start, date(2024, 2, 29)))
        self.assertEqual(len(data.pulse), 2)
        with self.assertRaises(ValueError):
            chart_range("Custom", date(2026, 1, 1), (date(2024, 3, 1), start))

    def test_empty_and_long_custom_ranges(self):
        data = build_chart_data([], "Custom", (date(2020, 1, 1), date(2026, 12, 25)))
        self.assertEqual((data.pressure, data.pulse), ((), ()))
        self.assertLessEqual(len(chart_ticks(data)), 12)

    def test_trend_weights_readings_equally_and_does_not_skip_empty_buckets(self):
        rows = [
            reading("2026-12-25 12:00:00", 180, 100, 90),
            reading("2026-12-25 09:30:00", 140, 80, 70),
            reading("2026-12-25 10:00:00", 160, 90, 80),
            reading("2026-12-25 09:00:00", 100, 60, 50),
        ]
        data = build_chart_data(rows, "1 day", today=date(2026, 12, 25))
        self.assertEqual([point.timestamp.hour for point in data.raw], [9, 9, 10, 12])
        pressure, pulse = build_trend_points(data)
        self.assertEqual([point.systolic for point in pressure], [400 / 3, 400 / 3, 180])
        self.assertEqual([point.reading_count for point in pressure], [3, 3, 1])
        self.assertEqual([point.bpm for point in pulse], [200 / 3, 200 / 3, 90])
        empty = build_chart_data([], "1 day", today=date(2026, 12, 25))
        self.assertEqual(build_trend_points(empty), ((), ()))

    def test_trend_uses_adjacent_calendar_buckets_at_boundaries(self):
        rows = [
            reading("2026-01-31 10:00:00", 100, 60, 50),
            reading("2026-02-01 10:00:00", 140, 80, 70),
            reading("2026-04-01 10:00:00", 180, 100, 90),
        ]
        data = build_chart_data(rows, "Custom", (date(2026, 1, 20), date(2026, 4, 5)))
        pressure, _ = build_trend_points(data)
        self.assertEqual([point.systolic for point in pressure], [120, 120, 180])
        self.assertEqual((pressure[0].first_date, pressure[0].last_date), (date(2026, 1, 31), date(2026, 2, 1)))


class ChartRenderingTests(unittest.TestCase):
    def test_combined_daily_chart_averages_and_leaves_missing_days_empty(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        rows = [
            reading("2026-12-19 09:00:00", 120, 80, 60),
            reading("2026-12-19 10:00:00", 140, 90, 80),
            reading("2026-12-20 09:00:00", 125, 75, 65),
            reading("2026-12-22 09:00:00", 135, 85, 75),
        ]
        data = daily_average_data(build_chart_data(rows, "7 Days", today=date(2026, 12, 25)))
        self.assertEqual([(p.systolic, p.diastolic, p.reading_count) for p in data.pressure],
                         [(130, 85, 2), (125, 75, 1), (135, 85, 1)])
        self.assertEqual([p.bpm for p in data.pulse], [70, 65, 75])
        details = draw_dashboard_chart(
            canvas, 1000, 500, data, DASHBOARD_NORMAL_PALETTE, targets=Targets(110, 140, 65, 90),
        )
        self.assertEqual(len(canvas.find_withtag("chart-axis")), 1)
        self.assertEqual(len(canvas.find_withtag("pressure-pair")), 3)
        self.assertEqual(len(canvas.find_withtag("daily-point")), 9)
        self.assertEqual(len(canvas.find_withtag("target-band")), 2)
        self.assertEqual(canvas.itemcget(canvas.find_withtag("chart-title")[0], "text"),
                         "Blood pressure and pulse")
        self.assertEqual(canvas.itemcget(canvas.find_withtag("systolic-target-band")[0], "fill"), "#dbeefa")
        self.assertEqual(canvas.itemcget(canvas.find_withtag("diastolic-target-band")[0], "fill"), "#def3e3")
        self.assertTrue(any("Daily average (2 readings)" in value and "130/85" in value
                            for value in details.values()))
        self.assertEqual(sum("No readings" in canvas.itemcget(item, "text")
                             for item in canvas.find_withtag("x-axis-tick")), 4)
        self.assertEqual(len(canvas.find_withtag("pulse-line")), 1)
        self.assertTrue(canvas.itemcget(canvas.find_withtag("pulse-line")[0], "dash"))
        self.assertTrue(all(canvas.coords(item)[0] < 500
                            for item in canvas.find_withtag("pressure-y-axis-tick")))
        self.assertTrue(all(canvas.coords(item)[0] > 500
                            for item in canvas.find_withtag("pulse-y-axis-tick")))

    def test_combined_raw_chart_uses_pairs_and_dashed_pulse_only(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        rows = [reading("2026-12-25 09:00:00", 120, 80, 60),
                reading("2026-12-25 10:00:00", 140, 90, 75)]
        data = build_chart_data(rows, "24 Hrs", today=date(2026, 12, 25))
        details = draw_dashboard_chart(canvas, 1000, 500, data, DASHBOARD_NORMAL_PALETTE)
        self.assertEqual(len(canvas.find_withtag("pressure-pair")), 2)
        self.assertEqual(len(canvas.find_withtag("raw-point")), 6)
        self.assertTrue(any("Time: 09:00:00" in value for value in details.values()))
        self.assertTrue(all(canvas.type(item) != "line"
                            for tag in ("systolic-series", "diastolic-series")
                            for item in canvas.find_withtag(tag)))
        line = canvas.find_withtag("pulse-line")[0]
        self.assertTrue(canvas.itemcget(line, "dash"))
        self.assertEqual(canvas.itemcget(line, "smooth"), "0")

    def test_combined_chart_pulse_scale_separates_overlapping_points(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        rows = [reading("2026-12-24 09:00:00", 120, 80, 80),
                reading("2026-12-25 09:00:00", 100, 90, 120)]
        raw_data = build_chart_data(rows, "7 Days", today=date(2026, 12, 25))
        for data in (raw_data, daily_average_data(raw_data)):
            with self.subTest(daily=data.daily_averages):
                draw_dashboard_chart(canvas, 1000, 500, data, DASHBOARD_NORMAL_PALETTE)
                diastolic = canvas.coords(canvas.find_withtag("diastolic-series")[0])
                pulse = canvas.coords(canvas.find_withtag("pulse-series")[0])
                self.assertGreater(pulse[1] - diastolic[1], 8)
                ticks = [(int(canvas.itemcget(item, "text")), canvas.coords(item)[1])
                         for item in canvas.find_withtag("pulse-y-axis-tick")]
                low, high = ticks[0], ticks[-1]
                expected_y = low[1] + (80 - low[0]) * (high[1] - low[1]) / (high[0] - low[0])
                self.assertAlmostEqual((pulse[1] + pulse[3]) / 2, expected_y)

    def test_combined_chart_handles_no_targets_empty_and_narrow_layout(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        data = daily_average_data(build_chart_data([], "7 Days", today=date(2026, 12, 25)))
        self.assertEqual(draw_dashboard_chart(canvas, 1000, 500, data, DASHBOARD_NORMAL_PALETTE), {})
        self.assertFalse(canvas.find_withtag("target-band"))
        self.assertTrue(any(canvas.itemcget(item, "text") == "No readings in this range"
                            for item in canvas.find_all() if canvas.type(item) == "text"))
        draw_dashboard_chart(canvas, 300, 200, data, DASHBOARD_NORMAL_PALETTE,
                             targets=Targets(100, 140, 60, 90))
        axes = canvas.find_withtag("chart-axis")
        if axes:
            self.assertTrue(all(canvas.bbox(item)[3] < canvas.coords(axes[0])[1]
                                for item in canvas.find_withtag("chart-legend")))
        else:
            self.assertTrue(canvas.find_withtag("chart-layout-warning"))
        self.assertTrue(all(
            0 <= canvas.bbox(item)[0] <= canvas.bbox(item)[2] <= 300
            and 0 <= canvas.bbox(item)[1] <= canvas.bbox(item)[3] <= 200
            for item in canvas.find_all() if canvas.bbox(item)
        ))

    def test_thirty_day_markers_show_daily_averages_in_all_line_styles(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        rows = [
            reading("2026-12-23 09:00:00", 121, 80, 61),
            reading("2026-12-23 10:00:00", 140, 90, 80),
            reading("2026-12-24 09:00:00", 150, 85, 75),
            reading("2026-12-25 09:00:00", 110, 70, 55),
        ]
        data = build_chart_data(rows, "30 Days", today=date(2026, 12, 25))
        for style in ("Straight Lines (Raw)", "Smoothed Trend Line", "Hybrid (Raw Dots + Smooth Line)"):
            with self.subTest(style=style):
                descriptions = draw_charts(canvas, 1000, 600, data, line_style=style)
                self.assertEqual(len(descriptions), 9)
                self.assertEqual(sum("Date: 23/12/2026" in text for text in descriptions.values()), 3)
                self.assertTrue(any(
                    "Daily average (2 readings)" in text and "131/85 mmHg" in text and "Bpm: 71" in text
                    for text in descriptions.values()
                ))
                self.assertTrue(any("Daily average (1 reading)" in text for text in descriptions.values()))
                self.assertFalse(any("Time:" in text for text in descriptions.values()))
                for series, value, axis in (("systolic", 131, "pressure"), ("diastolic", 85, "pressure"),
                                            ("pulse", 70.5, "pulse")):
                    marker = next(
                        item for item, text in descriptions.items()
                        if "Date: 23/12/2026" in text and f"{series}-series" in canvas.gettags(item)
                    )
                    _, y1, _, y2 = canvas.coords(marker)
                    ticks = canvas.find_withtag(f"{axis}-y-axis-tick")
                    low, high = (int(canvas.itemcget(item, "text").split()[0]) for item in (ticks[0], ticks[-1]))
                    bottom, top = (canvas.coords(item)[1] for item in (ticks[0], ticks[-1]))
                    self.assertAlmostEqual((y1 + y2) / 2, bottom - (value - low) * (bottom - top) / (high - low))
                    line = next(item for item in canvas.find_withtag(f"{series}-series")
                                if canvas.type(item) == "line")
                    line_y = canvas.coords(line)[1]
                    if style == "Straight Lines (Raw)":
                        self.assertAlmostEqual(line_y, (y1 + y2) / 2)
                    elif series != "diastolic":
                        self.assertNotAlmostEqual(line_y, (y1 + y2) / 2)

    def test_chart_gap_leaves_space_after_pressure_axis_labels(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        for period in ("24 Hrs", "7 Days", "30 Days", "All Readings"):
            for targets in (None, Targets(105, 150, 45, 95)):
                with self.subTest(period=period, targets=targets):
                    data = build_chart_data([], period, today=date(2026, 12, 25))
                    draw_charts(canvas, 1000, 413, data, targets=targets)
                    axes = [item for item in canvas.find_withtag("chart-axis") if canvas.type(item) == "rectangle"]
                    self.assertEqual(len(axes), 2)
                    labels = canvas.find_withtag("pressure-x-axis-tick")
                    self.assertTrue(labels)
                    label_bottom = max(canvas.bbox(item)[3] for item in labels)
                    self.assertGreaterEqual(canvas.coords(axes[1])[1] - label_bottom, 28)
                    self.assertFalse(canvas.find_withtag("target-value"))

    def test_requested_period_scales_appear_on_both_charts(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        today = date(2026, 12, 25)
        rows = [reading("2026-12-25 09:30:00", 134, 86, 65)]
        for period, expected in (
            ("24 Hrs", [f"{hour:02d}:00" for hour in range(24)] + ["24:00"]),
            ("7 Days", [f"{day} {half}" for day in ("Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri")
                        for half in ("AM", "PM")]),
            ("30 Days", [f"Day {day}" for day in range(1, 31)]),
        ):
            with self.subTest(period=period):
                data = build_chart_data(rows, period, today=today)
                draw_charts(canvas, 1000, 413, data, distinguish=True, dyslexia=True)
                for axis in ("pressure", "pulse"):
                    labels = canvas.find_withtag(f"{axis}-x-axis-tick")
                    self.assertEqual([canvas.itemcget(item, "text") for item in labels], expected)
                    self.assertEqual(len(canvas.find_withtag(f"{axis}-x-axis-mark")), len(expected))
                    self.assertTrue(all(0 <= canvas.bbox(item)[1] < canvas.bbox(item)[3] <= 413 for item in labels))
                    for left, right in zip(labels, labels[1:]):
                        self.assertLess(canvas.bbox(left)[2], canvas.bbox(right)[0])
                self.assertTrue(all(
                    canvas.itemcget(item, "text").endswith(" mmHg")
                    for item in canvas.find_withtag("pressure-y-axis-tick")
                ))
                self.assertTrue(all(
                    canvas.itemcget(item, "text").endswith(" bpm")
                    for item in canvas.find_withtag("pulse-y-axis-tick")
                ))
                marker = next(
                    item for item in canvas.find_withtag("systolic-series") if canvas.type(item) == "oval"
                )
                x1, _, x2, _ = canvas.coords(marker)
                start = data.start.toordinal()
                hour = 12 if period == "30 Days" else 9.5
                position = (today.toordinal() - start + hour / 24) / ((data.end - data.start).days + 1)
                self.assertAlmostEqual((x1 + x2) / 2, 230 + (975 - 230) * position, places=4)

    def test_axis_labels_are_readable_at_different_chart_widths(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        data = build_chart_data(
            [reading("2026-12-25 12:00:00", 134, 86, 65)], "1 day", today=date(2026, 12, 25),
        )
        for width in (300, 600, 1000):
            with self.subTest(width=width):
                draw_charts(canvas, width, 600, data, distinguish=True, dyslexia=True)
                labels = canvas.find_withtag("pressure-x-axis-tick")
                self.assertEqual(canvas.itemcget(labels[0], "text"), "00:00")
                self.assertEqual(canvas.itemcget(labels[-1], "text"), "24:00")
                for left, right in zip(labels, labels[1:]):
                    self.assertLess(canvas.bbox(left)[2], canvas.bbox(right)[0])
                for tag in ("pressure-y-axis-tick", "pulse-y-axis-tick"):
                    ticks = canvas.find_withtag(tag)
                    for lower, upper in zip(ticks, ticks[1:]):
                        self.assertGreater(canvas.bbox(lower)[1], canvas.bbox(upper)[3])
        data = build_chart_data([], "Custom", (date(2024, 1, 31), date(2024, 3, 3)))
        draw_charts(canvas, 600, 600, data)
        labels = canvas.find_withtag("pressure-x-axis-tick")
        for left, right in zip(labels, labels[1:]):
            self.assertLess(canvas.bbox(left)[2], canvas.bbox(right)[0])

    def test_target_bands_follow_bounds_and_do_not_change_pulse_scale(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        data = build_chart_data(
            [reading("2026-12-25 09:00:00", 120, 80, 65)], "1 day", today=date(2026, 12, 25)
        )
        draw_charts(canvas, 1000, 600, data)
        pulse_ticks = [
            canvas.itemcget(item, "text") for item in canvas.find_withtag("pulse-y-axis-tick")
        ]
        targets = Targets(105, 150, 45, 95)
        draw_charts(canvas, 1000, 600, data, targets=targets)
        self.assertFalse(canvas.find_withtag("target-value"))
        ticks = canvas.find_withtag("pressure-y-axis-tick")
        self.assertEqual(pulse_ticks, [
            canvas.itemcget(item, "text") for item in canvas.find_withtag("pulse-y-axis-tick")
        ])
        low, high = (int(canvas.itemcget(item, "text").split()[0]) for item in (ticks[0], ticks[-1]))
        bottom, top = (canvas.coords(item)[1] for item in (ticks[0], ticks[-1]))
        self.assertLessEqual(low, 45)
        self.assertGreaterEqual(high, 150)
        for name, lower, upper in (("systolic", 105, 150), ("diastolic", 45, 95)):
            item = canvas.find_withtag(f"{name}-target-band")[0]
            left, y_upper, right, y_lower = canvas.coords(item)
            self.assertEqual((left, right), (230, 975))
            self.assertAlmostEqual(y_upper, bottom - (upper - low) * (bottom - top) / (high - low))
            self.assertAlmostEqual(y_lower, bottom - (lower - low) * (bottom - top) / (high - low))
            boundaries = canvas.find_withtag(f"{name}-target-boundary")
            self.assertEqual(len(boundaries), 2)
            self.assertTrue(all(top <= canvas.coords(line)[1] <= bottom for line in boundaries))
            self.assertLess(canvas.find_all().index(item), canvas.find_all().index(canvas.find_withtag(f"{name}-series")[0]))
        self.assertNotEqual(
            canvas.itemcget(canvas.find_withtag("systolic-target-boundary")[0], "dash"),
            canvas.itemcget(canvas.find_withtag("diastolic-target-boundary")[0], "dash"),
        )
        self.assertEqual(
            [canvas.itemcget(item, "text") for item in canvas.find_withtag("target-legend")],
            ["Systolic range", "Diastolic range"],
        )
        for label in canvas.find_withtag("target-legend"):
            for tick in ticks:
                left, top, right, bottom = canvas.bbox(label)
                tick_left, tick_top, tick_right, tick_bottom = canvas.bbox(tick)
                self.assertTrue(right < tick_left or tick_right < left or bottom < tick_top or tick_bottom < top)
        draw_charts(canvas, 1000, 600, data, dyslexia=True, targets=Targets(80, 120, 70, 100))
        overlap = canvas.find_withtag("target-overlap")
        self.assertEqual(len(overlap), 1)
        fills = {canvas.itemcget(item, "fill") for item in canvas.find_withtag("target-band")}
        self.assertNotIn(canvas.itemcget(overlap[0], "fill"), fills)
        self.assertEqual(canvas.cget("background").lower(), "#faf8f5")
        draw_charts(canvas, 1000, 600, data)
        self.assertFalse(canvas.find_withtag("target-band"))
        self.assertFalse(canvas.find_withtag("target-boundary"))
        self.assertFalse(canvas.find_withtag("target-overlap"))
        self.assertFalse(canvas.find_withtag("target-value"))

    def test_equal_and_large_targets_remain_visible_without_readings(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        data = build_chart_data([], "1 day", today=date(2026, 12, 25))
        value = 9223372036854775807
        draw_charts(canvas, 1000, 600, data, targets=Targets(value, value, value, value))
        ticks = canvas.find_withtag("pressure-y-axis-tick")
        low, high = (int(canvas.itemcget(item, "text").split()[0]) for item in (ticks[0], ticks[-1]))
        bottom, top = (canvas.coords(item)[1] for item in (ticks[0], ticks[-1]))
        self.assertLess(low, value)
        self.assertGreater(high, value)
        for name in ("systolic", "diastolic"):
            boundaries = canvas.find_withtag(f"{name}-target-boundary")
            self.assertEqual(len(boundaries), 1)
            self.assertTrue(top <= canvas.coords(boundaries[0])[1] <= bottom)
        empty_labels = [
            item for item in canvas.find_all()
            if canvas.type(item) == "text" and canvas.itemcget(item, "text") == "No readings in this range"
        ]
        self.assertEqual(len(empty_labels), 2)

    def test_large_readings_are_plotted_inside_both_axes(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        maximum = 9223372036854775807
        data = build_chart_data(
            [reading("2026-12-25 12:00:00", maximum, maximum, maximum)],
            "1 day", today=date(2026, 12, 25),
        )
        draw_charts(canvas, 1000, 600, data)
        for axis, series in (("pressure", "systolic"), ("pulse", "pulse")):
            ticks = canvas.find_withtag(f"{axis}-y-axis-tick")
            top, bottom = canvas.coords(ticks[-1])[1], canvas.coords(ticks[0])[1]
            marker = canvas.find_withtag(f"{series}-series")[0]
            _, y1, _, y2 = canvas.coords(marker)
            self.assertLess(top, (y1 + y2) / 2)
            self.assertLess((y1 + y2) / 2, bottom)

    def test_narrow_chart_keeps_target_bands_without_range_labels(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        data = build_chart_data([], "1 day", today=date(2026, 12, 25))
        value = 9223372036854775807
        draw_charts(canvas, 300, 600, data, dyslexia=True, targets=Targets(value, value, value, value))
        self.assertFalse(canvas.find_withtag("target-value"))
        self.assertEqual(len(canvas.find_withtag("target-band")), 2)
        self.assertEqual(len(canvas.find_withtag("target-legend")), 2)

    def test_dyslexia_style_applies_to_empty_charts(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        data = build_chart_data([], "1 day", today=date(2026, 12, 25))
        draw_charts(canvas, 1000, 600, data, dyslexia=True)
        self.assertEqual(canvas.cget("background").lower(), "#faf8f5")
        empty_labels = [
            item for item in canvas.find_all()
            if canvas.type(item) == "text" and canvas.itemcget(item, "text") == "No readings in this range"
        ]
        self.assertEqual(len(empty_labels), 2)
        self.assertTrue(all(canvas.itemcget(item, "fill").lower() == "#333333" for item in empty_labels))

    def test_smooth_lines_pass_through_points_without_overshooting(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        rows = [
            reading("2026-12-25 09:00:00", 120, 80, 60),
            reading("2026-12-25 10:00:00", 140, 90, 75),
            reading("2026-12-25 11:00:00", 115, 70, 65),
            reading("2026-12-25 12:00:00", 125, 76, 80),
        ]
        data = build_chart_data(rows, "1 day", today=date(2026, 12, 25))
        draw_charts(canvas, 1000, 600, data, distinguish=True, line_style="Smoothed Trend Line")
        for series in ("systolic", "diastolic", "pulse"):
            items = canvas.find_withtag(f"{series}-series")
            line = next(item for item in items if canvas.type(item) == "line")
            markers = [item for item in items if canvas.type(item) != "line"]
            self.assertEqual(canvas.itemcget(line, "smooth"), "raw")
            self.assertEqual(float(canvas.itemcget(line, "width")), 2)
            coordinates = canvas.coords(line)
            self.assertEqual(len(markers), 4)
            self.assertEqual(len(coordinates), 2 + 6 * (len(markers) - 1))
            for index, marker in enumerate(markers):
                x1, y1, x2, y2 = canvas.coords(marker)
                self.assertAlmostEqual(coordinates[index * 6], (x1 + x2) / 2)
                self.assertAlmostEqual(coordinates[index * 6 + 1], (y1 + y2) / 2)
            for index in range(len(markers) - 1):
                start = index * 6
                lower = min(coordinates[start + 1], coordinates[start + 7])
                upper = max(coordinates[start + 1], coordinates[start + 7])
                self.assertTrue(lower <= coordinates[start + 3] <= upper)
                self.assertTrue(lower <= coordinates[start + 5] <= upper)

    def test_fractional_pressure_averages_are_displayed_and_plotted_as_whole_numbers(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        rows = [
            reading("2026-12-25 09:00:00", 120, 80, 60),
            reading("2026-12-25 09:30:00", 121, 81, 75),
        ]
        data = build_chart_data(rows, "1 day", today=date(2026, 12, 25))
        self.assertEqual((data.pressure[0].systolic, data.pressure[0].diastolic), (120.5, 80.5))
        self.assertEqual(data.pulse[0].bpm, 67.5)
        details = draw_charts(canvas, 1000, 600, data, line_style="Smoothed Trend Line")
        self.assertEqual(len(details), 3)
        for text in details.values():
            self.assertIn("Blood pressure: 121/81 mmHg", text)
            self.assertIn("Bpm: 68", text)
        ticks = canvas.find_withtag("pressure-y-axis-tick")
        low, high = (int(canvas.itemcget(item, "text").split()[0]) for item in (ticks[0], ticks[-1]))
        bottom, top = (canvas.coords(item)[1] for item in (ticks[0], ticks[-1]))
        marker = next(item for item in details if canvas.itemcget(item, "fill") == "#db6a00")
        _, y1, _, y2 = canvas.coords(marker)
        self.assertAlmostEqual((y1 + y2) / 2, bottom - (121 - low) * (bottom - top) / (high - low))
        ticks = canvas.find_withtag("pulse-y-axis-tick")
        low, high = (int(canvas.itemcget(item, "text").split()[0]) for item in (ticks[0], ticks[-1]))
        bottom, top = (canvas.coords(item)[1] for item in (ticks[0], ticks[-1]))
        marker = next(item for item in details if canvas.itemcget(item, "fill") == "#009b73")
        _, y1, _, y2 = canvas.coords(marker)
        self.assertAlmostEqual((y1 + y2) / 2, bottom - (67.5 - low) * (bottom - top) / (high - low))

    def test_pulse_line_integer_scales_and_left_legends(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        rows = [
            reading("2026-12-25 09:00:00", 120, 80, 60),
            reading("2026-12-25 09:30:00", 140, 90, 75),
            reading("2026-12-25 10:00:00", 115, 70, 65),
        ]
        data = build_chart_data(rows, "1 day", today=date(2026, 12, 25))
        draw_charts(canvas, 1000, 600, data, line_style="Smoothed Trend Line")
        series = canvas.find_withtag("pulse-series")
        self.assertEqual([canvas.type(item) for item in series], ["line", "oval", "oval"])
        self.assertEqual(canvas.itemcget(series[0], "smooth"), "0")
        self.assertEqual(float(canvas.itemcget(series[0], "width")), 2)
        ticks = canvas.find_withtag("y-axis-tick")
        self.assertGreaterEqual(len(ticks), 4)
        for item in ticks:
            int(canvas.itemcget(item, "text").split()[0])
        legends = canvas.find_withtag("chart-legend")
        self.assertEqual([canvas.itemcget(item, "text") for item in legends], ["Systolic", "Diastolic", "Bpm"])
        self.assertTrue(all(canvas.coords(item)[0] < 190 for item in legends))
        draw_charts(canvas, 1000, 600, build_chart_data(rows[:1], "1 day", today=date(2026, 12, 25)))
        self.assertEqual([canvas.type(item) for item in canvas.find_withtag("pulse-series")], ["oval"])

    def test_line_styles_plot_raw_spikes_and_trend_without_clipping(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        rows = [
            reading("2026-12-25 09:00:00", 100, 60, 50),
            reading("2026-12-25 10:00:00", 200, 100, 100),
            reading("2026-12-25 11:00:00", 120, 80, 70),
        ]
        data = build_chart_data(rows, "1 day", today=date(2026, 12, 25))
        for style in ("Straight Lines (Raw)", "Smoothed Trend Line", "Hybrid (Raw Dots + Smooth Line)"):
            with self.subTest(style=style):
                descriptions = draw_charts(canvas, 1000, 600, data, line_style=style)
                raw = style != "Smoothed Trend Line"
                self.assertEqual(len(canvas.find_withtag("raw-point")), 9 if raw else 0)
                self.assertEqual(len(canvas.find_withtag("trend-point")), 0 if raw else 9)
                line = next(item for item in canvas.find_withtag("systolic-series") if canvas.type(item) == "line")
                self.assertEqual(canvas.itemcget(line, "smooth"), "0" if style == "Straight Lines (Raw)" else "raw")
                for tag in ("systolic", "diastolic", "pulse"):
                    line = next(
                        item for item in canvas.find_withtag(f"{tag}-series") if canvas.type(item) == "line"
                    )
                    self.assertEqual(float(canvas.itemcget(line, "width")), 2)
                for tag in ("systolic", "diastolic", "bpm"):
                    line = next(
                        item for item in canvas.find_withtag(f"{tag}-legend-symbol") if canvas.type(item) == "line"
                    )
                    self.assertEqual(float(canvas.itemcget(line, "width")), 2)
                if raw:
                    self.assertTrue(any("Blood pressure: 200/100 mmHg" in text for text in descriptions.values()))
                    marker = next(
                        item for item, text in descriptions.items()
                        if "200/100" in text and canvas.itemcget(item, "fill") == "#db6a00"
                    )
                    _, y1, _, y2 = canvas.coords(marker)
                    ticks = canvas.find_withtag("pressure-y-axis-tick")
                    top = canvas.coords(ticks[-1])[1]
                    bottom = canvas.coords(ticks[0])[1]
                    self.assertLessEqual(top, (y1 + y2) / 2)
                    self.assertLessEqual((y1 + y2) / 2, bottom)
                else:
                    self.assertTrue(all("3-bucket moving average" in text for text in descriptions.values()))
                    self.assertTrue(any("Blood pressure: 140/80 mmHg" in text for text in descriptions.values()))


if __name__ == "__main__":
    unittest.main()
