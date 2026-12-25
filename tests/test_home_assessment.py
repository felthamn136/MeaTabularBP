import sqlite3
import tempfile
import tkinter as tk
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from bp_app.display import center_window, create_calendar_icon, parse_custom_date
from bp_app.home_assessment import assessment_warnings, build_assessment, load_assessment_readings
from bp_app.home_assessment_view import HomeAssessmentDialog
from bp_app.sessions import assign_readings, create_session
from bp_app.storage import archive_readings


class HomeAssessmentTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "readings.sqlite3"
        rows = []
        for day in range(1, 5):
            for time in ("08:00:00", "08:01:00", "20:00:00", "20:01:00"):
                rows.append((
                    f"2026-01-{day:02d} {time}", 160 if day == 1 else 120,
                    100 if day == 1 else 80, 70, 0, 0,
                ))
        archive_readings(self.database, rows)

    def test_selected_readings_and_first_day_are_separate_from_database(self):
        start, end = date(2026, 1, 1), date(2026, 1, 4)
        original_database = self.database.read_bytes()
        readings = load_assessment_readings(self.database, start, end)
        assessment = build_assessment(start, end, readings, [r.timestamp for r in readings])
        self.assertEqual(assessment.average, (120, 80))
        self.assertEqual(len(assessment.included), 12)
        self.assertEqual(sum(assessment.disposition(r) == "Excluded: day 1" for r in readings), 4)
        self.assertEqual(load_assessment_readings(self.database, start, end), readings)
        self.assertEqual(self.database.read_bytes(), original_database)
        subset = build_assessment(start, end, readings, [readings[0].timestamp, readings[4].timestamp])
        self.assertEqual(subset.average, (120, 80))
        self.assertEqual(subset.disposition(readings[5]), "Not selected")

    def test_missing_first_day_does_not_exclude_first_available_day(self):
        readings = load_assessment_readings(self.database, date(2026, 1, 1), date(2026, 1, 4))
        remaining = [r.timestamp for r in readings if r.timestamp.date() > date(2026, 1, 1)]
        assessment = build_assessment(date(2026, 1, 1), date(2026, 1, 4), readings, remaining)
        self.assertEqual(len(assessment.included), 12)
        self.assertTrue(any("01/01/2026: no readings confirmed" in warning for warning in assessment_warnings(assessment)))
        first_only = build_assessment(date(2026, 1, 1), date(2026, 1, 4), readings, [readings[0].timestamp])
        self.assertIsNone(first_only.average)
        with self.assertRaisesRegex(ValueError, "at least one"):
            build_assessment(date(2026, 1, 1), date(2026, 1, 4), readings, ())

    def test_rounding_and_invalid_selected_values(self):
        readings = load_assessment_readings(self.database, date(2026, 1, 1), date(2026, 1, 4))
        pair = (
            readings[4],
            replace(readings[5], systolic=121, diastolic=81),
        )
        assessment = build_assessment(date(2026, 1, 1), date(2026, 1, 4), pair, [r.timestamp for r in pair])
        self.assertEqual(assessment.average, (121, 81))
        bad = (replace(pair[0], systolic=0),)
        with self.assertRaisesRegex(ValueError, "non-positive"):
            build_assessment(date(2026, 1, 1), date(2026, 1, 4), bad, [bad[0].timestamp])
        with self.assertRaisesRegex(ValueError, "no longer available"):
            build_assessment(date(2026, 1, 1), date(2026, 1, 4), pair, [datetime(2026, 1, 3)])

    def test_timing_warnings_use_explicit_matching_session_assignments(self):
        day = "2026-01-02"
        session = create_session(self.database, day, "morning")
        assign_readings(self.database, session, (f"{day} 08:00:00", f"{day} 08:01:00"))
        start, end = date(2026, 1, 1), date(2026, 1, 4)
        readings = load_assessment_readings(self.database, start, end)
        assessment = build_assessment(start, end, readings, [r.timestamp for r in readings])
        warnings = assessment_warnings(assessment)
        self.assertFalse(any("02/01/2026: consecutive morning" in warning for warning in warnings))
        self.assertTrue(any("02/01/2026: no confirmed readings in an evening session" in warning for warning in warnings))
        self.assertTrue(any("no assigned session" in warning for warning in warnings))
        self.assertTrue(any("not been verified" in warning for warning in warnings))

        with closing(sqlite3.connect(self.database)) as connection:
            with connection:
                connection.execute("UPDATE readings SET datetime = ? WHERE datetime = ?",
                                   (f"{day} 08:00:30", f"{day} 08:01:00"))
        readings = load_assessment_readings(self.database, start, end)
        assessment = build_assessment(start, end, readings, [r.timestamp for r in readings])
        self.assertTrue(any("less than one minute" in warning for warning in assessment_warnings(assessment)))

    def test_mismatched_session_dates_are_not_inferred_as_valid_sessions(self):
        session = create_session(self.database, "2026-01-01", "morning")
        assign_readings(self.database, session, ("2026-01-02 08:00:00", "2026-01-02 08:01:00"))
        start, end = date(2026, 1, 1), date(2026, 1, 4)
        readings = load_assessment_readings(self.database, start, end)
        assessment = build_assessment(start, end, readings, [r.timestamp for r in readings])
        warnings = assessment_warnings(assessment)
        self.assertTrue(any("02/01/2026: some session dates differ" in warning for warning in warnings))
        self.assertTrue(any("02/01/2026: no confirmed readings in a morning session" in warning for warning in warnings))

    def test_dialog_requires_review_and_invalidates_changed_selection_or_data(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        icons = (create_calendar_icon(root, "#315d8a"), create_calendar_icon(root, "#999999"))
        opened = []
        dialog = HomeAssessmentDialog(
            root, self.database, parse_custom_date, center_window, icons,
            lambda assessment, parent: opened.append((assessment, parent)),
        )
        self.addCleanup(lambda: dialog.destroy() if dialog.winfo_exists() else None)
        dialog.start.set("01/01/2026")
        dialog.end.set("04/01/2026")
        dialog.load_period()
        self.assertEqual(len(dialog.candidates), 16)
        self.assertTrue(all(
            dialog.readings_table.item(item, "values")[-1] == "Not selected"
            for item in dialog.readings_table.get_children()
        ))
        with patch("bp_app.home_assessment_view.messagebox.askyesno", return_value=True):
            dialog.confirm_all()
        dialog.calculate()
        self.assertEqual(dialog.assessment.average, (120, 80))
        self.assertIn("not been verified", dialog.result.get("1.0", "end"))
        dialog.report()
        self.assertIs(opened[0][0], dialog.assessment)
        dialog.readings_table.selection_set("4")
        dialog.change_selection(False)
        self.assertIsNone(dialog.assessment)
        self.assertTrue(dialog.report_button.instate(["disabled"]))
        dialog.calculate()
        self.assertEqual(len(dialog.assessment.included), 11)
        archive_readings(self.database, [("2026-01-03 12:00:00", 125, 75, 65, 0, 0)])
        with patch("bp_app.home_assessment_view.messagebox.showerror") as error:
            dialog.calculate()
        error.assert_called_once()
        self.assertIsNone(dialog.assessment)
        self.assertIsNone(dialog.loaded_period)
        dialog.close()


if __name__ == "__main__":
    unittest.main()
