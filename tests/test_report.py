import gc
import re
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from reportlab.platypus import Image, Paragraph, Table
from reportlab.lib import colors

from bp_app.automatic_sessions import AutomaticSessionSettings, load_settings, save_settings
from bp_app.dashboard import DASHBOARD_NORMAL_PALETTE
from bp_app.display import ReadingDisplay, center_window, create_calendar_icon, parse_custom_date
from bp_app.csv_import import ImportReading, ImportRow, save_import
from bp_app.gp_details import GPDetails, GPDetailsSnapshot, save_gp_details
from bp_app.home_assessment import build_assessment, load_assessment_readings
from bp_app.medications import EventInput, MedicationInput, load_medication_workspace, save_medication, save_medication_event
from bp_app.manual_entry import ManualMeasurement, save_manual_measurements
from bp_app.notes import load_note, save_note
from bp_app.personal_details import PersonalDetails, PersonalDetailsSnapshot, save_personal_details
from bp_app.preview_files import PreviewLease, cleanup_abandoned_previews, preview_root
from bp_app.report_chart import PDFChartCanvas, PDFStatisticsCanvas, StatisticsSnapshot, report_chart_data
from bp_app.report_data import ReportEvent, ReportOptions, earliest_report_date, load_report_data
from bp_app.report_pdf import ReadingChart, build_report_pdf, register_report_fonts, rounded_average
from bp_app.report_view import ReportDialog
from bp_app.schema import connect_database
from bp_app.sessions import assign_readings, create_session
from bp_app.storage import archive_readings
from bp_app.targets import Targets, load_targets, save_targets


PATIENT = PersonalDetails("Example Patient", "1980-01-02", "1 Example Street", "", "Exampletown", "", "AA1 1AA", "01234", "", "123", "")
GP = GPDetails("Dr Example", "Example Practice", "", "", "", "", "", "", "")
OPTIONS = ReportOptions(date(2026, 1, 1), date(2026, 1, 2), True, True, True, True)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "readings.sqlite3"

    def populate(self):
        save_personal_details(self.database, PersonalDetailsSnapshot(None, None), PATIENT)
        save_gp_details(self.database, GPDetailsSnapshot(None, None), GP)
        save_targets(self.database, load_targets(self.database), Targets(100, 140, 60, 90))
        archive_readings(self.database, [
            ("2025-12-31 23:59:59", "119", "70", "60", "0", "0"),
            ("2026-01-01 00:00:00", "120", "71", "61", "0", "1"),
            ("2026-01-02 23:59:59", "121", "72", "62", "1", "0"),
            ("2026-01-03 00:00:00", "122", "73", "63", "0", "0"),
        ])
        session = create_session(self.database, "2025-12-31", "evening")
        assign_readings(self.database, session, ("2025-12-31 23:59:59", "2026-01-01 00:00:00"))
        note = load_note(self.database, "2026-01-01 00:00:00")
        save_note(self.database, note, "Sensitive measurement note")
        save_medication(self.database, MedicationInput("Example drug", "5 mg", "daily", "", "", "active"))
        medication = load_medication_workspace(self.database)[0][0]
        save_medication_event(self.database, medication, EventInput("2026-01-02", "unsure", "", "Sensitive event note"))
        medication = load_medication_workspace(self.database)[0][0]
        save_medication_event(self.database, medication, EventInput("2026-01-03", "taken", "", "Outside period"))

    def test_overnight_assessment_requires_report_to_include_measurement_date(self):
        self.populate()
        save_settings(self.database, load_settings(self.database), AutomaticSessionSettings(True, "18:00", "10:00"))
        archive_readings(self.database, [
            ("2026-01-02 18:30:00", 120, 80, 70, 0, 0),
            ("2026-01-03 08:00:00", 120, 80, 70, 0, 0),
        ])
        candidates = load_assessment_readings(self.database, OPTIONS.start, OPTIONS.end)
        assessment = build_assessment(OPTIONS.start, OPTIONS.end, candidates, [r.timestamp for r in candidates])
        with self.assertRaisesRegex(ValueError, "Extend the report period"):
            load_report_data(self.database, replace(OPTIONS, assessment=assessment))
        report = load_report_data(self.database, replace(OPTIONS, end=date(2026, 1, 3), assessment=assessment))
        self.assertIn(datetime(2026, 1, 3, 8), [r.timestamp for r in report.readings])

    def test_abandoned_previews_are_cleaned_without_touching_live_or_unrelated_files(self):
        script = (
            "import os,sys; from pathlib import Path; "
            "from bp_app.preview_files import PreviewLease; "
            "lease=PreviewLease(Path(sys.argv[1])); "
            "lease.create().write_bytes(b'synthetic preview'); os._exit(23)"
        )
        child = subprocess.run([sys.executable, "-c", script, str(self.database)], check=False)
        self.assertEqual(child.returncode, 23)
        root = preview_root(self.database)
        abandoned = next(root.iterdir())
        self.assertEqual(len(list(abandoned.glob("report-*.pdf"))), 1)
        live = PreviewLease(self.database)
        live_file = live.create()
        live_file.write_bytes(b"live preview")
        unrelated = root / "unrelated.pdf"
        unrelated.write_bytes(b"do not remove")
        try:
            self.assertEqual(cleanup_abandoned_previews(self.database), [])
            self.assertFalse(abandoned.exists())
            self.assertEqual(live_file.read_bytes(), b"live preview")
            self.assertEqual(unrelated.read_bytes(), b"do not remove")
        finally:
            self.assertEqual(live.close(), [])

    def test_failed_abandoned_preview_cleanup_is_reported_and_can_be_retried(self):
        lease = PreviewLease(self.database)
        preview = lease.create()
        preview.write_bytes(b"synthetic preview")
        lease.connection.close()
        with patch("bp_app.preview_files._remove_previews", return_value=["preview is locked"]):
            self.assertEqual(cleanup_abandoned_previews(self.database), ["preview is locked"])
        self.assertTrue(preview.exists())
        self.assertEqual(cleanup_abandoned_previews(self.database), [])
        self.assertFalse(preview.exists())

    def test_preview_in_another_running_process_is_not_removed(self):
        script = (
            "import sys; from pathlib import Path; "
            "from bp_app.preview_files import PreviewLease; "
            "lease=PreviewLease(Path(sys.argv[1])); preview=lease.create(); "
            "preview.write_bytes(b'active'); print(preview,flush=True); "
            "input(); sys.exit(bool(lease.close()))"
        )
        child = subprocess.Popen(
            [sys.executable, "-c", script, str(self.database)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            path = Path(child.stdout.readline().strip())
            self.assertTrue(path.is_file())
            self.assertEqual(cleanup_abandoned_previews(self.database), [])
            self.assertEqual(path.read_bytes(), b"active")
        finally:
            _, errors = child.communicate(input="\n", timeout=15)
        self.assertEqual(child.returncode, 0, errors)
        self.assertFalse(path.exists())

    def test_incomplete_lease_does_not_silently_leave_a_preview(self):
        lease = PreviewLease(self.database)
        preview = lease.create()
        preview.write_bytes(b"synthetic preview")
        lease.connection.close()
        (lease.directory / "ready").unlink()
        failures = cleanup_abandoned_previews(self.database)
        self.assertIn("preview lease is incomplete", failures[0])
        self.assertTrue(preview.exists())

    def test_preview_removed_by_another_cleanup_does_not_raise(self):
        lease = PreviewLease(self.database)
        preview = lease.create()
        lease.connection.close()
        with patch("bp_app.preview_files._is_reparse_point", side_effect=[False, FileNotFoundError()]):
            self.assertEqual(cleanup_abandoned_previews(self.database), [])
        self.assertTrue(preview.exists())
        self.assertEqual(cleanup_abandoned_previews(self.database), [])

    def test_requires_valid_patient_identity(self):
        with self.assertRaisesRegex(ValueError, "personal details"):
            load_report_data(self.database, OPTIONS)
        save_personal_details(self.database, PersonalDetailsSnapshot(None, None), PATIENT)
        with closing(connect_database(self.database)) as connection:
            connection.execute("UPDATE personal_details SET date_of_birth = '2999-01-01', revision = ?", ("b" * 32,))
            connection.commit()
        with self.assertRaises(ValueError):
            load_report_data(self.database, OPTIONS)

    def test_inclusive_dates_explicit_sessions_and_optional_data(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        self.assertEqual([r.systolic for r in data.readings], [120, 121])
        self.assertEqual(data.sessions[0].period, "evening")
        self.assertEqual([r.systolic for r in data.sessions[0].readings], [120])
        self.assertIsNone(data.readings[1].session_id)
        self.assertEqual(data.readings[0].note, "Sensitive measurement note")
        self.assertEqual([e.event.reported_status for e in data.events], ["unsure"])
        self.assertEqual(data.events[0].event.notes, "Sensitive event note")
        excluded = load_report_data(self.database, replace(OPTIONS, include_medications=False, include_events=False, include_notes=False))
        self.assertEqual((excluded.medications, excluded.events), ((), ()))
        self.assertTrue(all(not r.note for r in excluded.readings))
        events_only = load_report_data(self.database, replace(OPTIONS, include_medications=False))
        self.assertEqual(events_only.medications, ())
        self.assertEqual(events_only.events[0].medication_name, "Example drug")
        with self.assertRaises(ValueError):
            load_report_data(self.database, replace(OPTIONS, start=date(2026, 1, 3)))

    def test_assessment_is_separate_and_requires_matching_report_snapshot(self):
        self.populate()
        readings = load_assessment_readings(self.database, OPTIONS.start, OPTIONS.end)
        assessment = build_assessment(OPTIONS.start, OPTIONS.end, readings, [r.timestamp for r in readings])
        options = replace(OPTIONS, assessment=assessment)
        data = load_report_data(self.database, options)
        self.assertEqual(assessment.average, (121, 72))
        with patch("bp_app.report_pdf.BaseDocTemplate.build") as build:
            build_report_pdf(data, Path(self.folder.name) / "unused.pdf")
        story = build.call_args.args[0]
        self.assertTrue(any(
            isinstance(item, Paragraph) and "Home-monitoring assessment" in item.getPlainText() for item in story
        ))
        assessment_table = next(
            item for item in story if isinstance(item, Table)
            and len(item._cellvalues[0]) == 4 and item._cellvalues[0][-1].getPlainText() == "Assessment"
        )
        self.assertEqual([row[-1].getPlainText() for row in assessment_table._cellvalues[1:]],
                         ["Excluded: day 1", "Included"])
        output = Path(self.folder.name) / "assessment.pdf"
        build_report_pdf(data, output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))
        with self.assertRaisesRegex(ValueError, "complete assessment period"):
            load_report_data(self.database, replace(options, start=date(2026, 1, 2)))
        archive_readings(self.database, [("2026-01-02 12:00:00", 125, 75, 65, 0, 0)])
        with self.assertRaisesRegex(ValueError, "changed since assessment review"):
            load_report_data(self.database, options)
        self.assertEqual(len(load_report_data(self.database, OPTIONS).readings), 3)

    def test_assessment_report_option_is_reviewed_and_invalidates_preview(self):
        self.populate()
        readings = load_assessment_readings(self.database, OPTIONS.start, OPTIONS.end)
        assessment = build_assessment(OPTIONS.start, OPTIONS.end, readings, [r.timestamp for r in readings])
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        icons = (create_calendar_icon(root, "#315d8a"), create_calendar_icon(root, "#999999"))
        dialog = ReportDialog(root, self.database, parse_custom_date, center_window, icons, assessment=assessment)
        self.assertEqual(dialog.period.get(), "Custom")
        self.assertIs(dialog.selected_options().assessment, assessment)
        with patch("bp_app.report_view.os.startfile"):
            dialog.preview()
        self.assertIsNotNone(dialog.preview_bytes)
        dialog.include_assessment.set(False)
        self.assertIsNone(dialog.preview_bytes)
        self.assertIsNone(dialog.selected_options().assessment)
        self.assertTrue(dialog.close())

    def test_dashboard_assessment_to_report_uses_reviewed_data(self):
        self.populate()
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = ReadingDisplay(root, Path(self.folder.name), Path(self.folder.name), self.database)
        app.dashboard.show_daily_averages.set(False)
        app.dashboard.show_target_bands.set(False)
        app.dashboard.assessment_button.invoke()
        assessment_dialog = app.assessment_dialog
        assessment_dialog.start.set("01/01/2026")
        assessment_dialog.end.set("02/01/2026")
        assessment_dialog.load_period()
        with patch("bp_app.home_assessment_view.messagebox.askyesno", return_value=True):
            assessment_dialog.confirm_all()
        assessment_dialog.calculate()
        assessment_dialog.report()
        report_dialog = app.report_dialog
        self.assertIs(report_dialog.selected_options().assessment, assessment_dialog.assessment)
        self.assertFalse(report_dialog.selected_options().daily_averages)
        self.assertFalse(report_dialog.selected_options().show_ranges)
        report_dialog.include_statistics.set(True)
        with patch("bp_app.report_view.os.startfile"):
            report_dialog.preview()
        self.assertIsNotNone(report_dialog.preview_bytes)

        session = create_session(self.database, "2026-01-02", "morning")
        assign_readings(self.database, session, ("2026-01-02 23:59:59",))
        with patch("bp_app.report_view.messagebox.showerror") as error:
            report_dialog.preview()
        error.assert_called_once()
        self.assertIn("changed since assessment review", error.call_args.args[1])
        self.assertIsNone(report_dialog.preview_bytes)
        report_dialog.include_assessment.set(False)
        with patch("bp_app.report_view.os.startfile"):
            report_dialog.preview()
        self.assertIsNotNone(report_dialog.preview_bytes)
        self.assertTrue(report_dialog.close())
        self.assertIs(root.grab_current(), assessment_dialog)
        assessment_dialog.close()

    def test_patient_and_gp_details_are_read_from_one_snapshot(self):
        self.populate()
        with closing(connect_database(self.database)) as connection:
            connection.execute("PRAGMA journal_mode = WAL")

        class InterleavedConnection:
            def __init__(inner_self, connection):
                inner_self.connection = connection

            def execute(inner_self, sql, *args):
                result = inner_self.connection.execute(sql, *args)
                if "FROM personal_details" in sql:
                    with closing(connect_database(self.database)) as writer:
                        with writer:
                            writer.execute("UPDATE gp_details SET practitioner_name = ?, revision = ?",
                                           ("New GP", "c" * 32))
                return result

            def close(inner_self):
                inner_self.connection.close()

        with patch("bp_app.report_data.connect_database",
                   side_effect=lambda *args, **kwargs: InterleavedConnection(connect_database(*args, **kwargs))):
            data = load_report_data(self.database, OPTIONS)
        self.assertEqual(data.gp.practitioner_name, "Dr Example")
        with closing(connect_database(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT practitioner_name FROM gp_details").fetchone()[0], "New GP")

    def test_history_icons_notes_and_unrecognized_flags(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        reading = data.readings[0]
        readings = tuple(
            replace(reading, movement=movement, heartbeat=heartbeat, note=f"Note {index}")
            for index, (movement, heartbeat) in enumerate(((0, 0), (1, 0), (0, 1), (1, 1), (2, -1)))
        )

        def history_table(report):
            with patch("bp_app.report_pdf.BaseDocTemplate.build") as build:
                build_report_pdf(report, Path(self.folder.name) / "unused.pdf")
            return next(
                item for item in build.call_args.args[0]
                if isinstance(item, Table)
                and len(item._cellvalues[0]) == 6
                and item._cellvalues[0][4].getPlainText() == "Observations"
            )

        history = history_table(replace(data, readings=readings))
        headers = [cell.getPlainText() for cell in history._cellvalues[0]]
        self.assertEqual(headers[-2:], ["Observations", "Measurement notes"])
        rows = history._cellvalues[1:]
        self.assertEqual(rows[0][4].getPlainText(), "")
        self.assertEqual([row[5].getPlainText() for row in rows], [f"Note {i}" for i in range(5)])
        for row, expected in zip(rows[1:4], (("arm.png", None), (None, "heart.png"), ("arm.png", "heart.png"))):
            icons = row[4][0]._cellvalues[0]
            self.assertEqual(
                tuple(Path(icon.filename).name if isinstance(icon, Image) else None for icon in icons),
                expected,
            )
        self.assertIn("Unrecognized movement flag: 2", rows[4][4][0].getPlainText())
        self.assertIn("Unrecognized heartbeat flag: -1", rows[4][4][1].getPlainText())
        excluded = history_table(replace(data, readings=readings, options=replace(OPTIONS, include_notes=False)))
        self.assertTrue(all(not row[5].getPlainText() for row in excluded._cellvalues[1:]))

        with patch("bp_app.report_pdf.BaseDocTemplate.build") as build:
            build_report_pdf(
                replace(data, readings=readings, options=replace(OPTIONS, include_observations=False)),
                Path(self.folder.name) / "unused.pdf",
            )
        story = build.call_args.args[0]
        history = next(
            item for item in story
            if isinstance(item, Table)
            and len(item._cellvalues[0]) == 5
            and item._cellvalues[0][-1].getPlainText() == "Measurement notes"
        )
        self.assertEqual(
            [cell.getPlainText() for cell in history._cellvalues[0]],
            ["Date and time", "Systolic", "Diastolic", "Pulse", "Measurement notes"],
        )
        self.assertEqual(
            [row[-1].getPlainText() for row in history._cellvalues[1:]],
            [f"Note {i}" for i in range(5)],
        )
        self.assertFalse(any(
            isinstance(item, Table) and len(item._cellvalues[0]) == 4
            and isinstance(item._cellvalues[0][0], Image)
            and item._cellvalues[0][1].getPlainText() == "Movement detected"
            for item in story
        ))
        output = Path(self.folder.name) / "without-observations.pdf"
        build_report_pdf(replace(data, options=replace(OPTIONS, include_observations=False)), output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))

        long_note = replace(reading, movement=1, heartbeat=1, note="Long measurement note. " * 1200)
        output = Path(self.folder.name) / "long-note.pdf"
        build_report_pdf(replace(data, readings=(long_note,)), output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))

    def test_manual_provenance_in_history_with_and_without_observations(self):
        self.populate()
        save_manual_measurements(self.database, [ManualMeasurement(datetime(2026, 1, 1, 10), 125, 82, 67)])
        data = load_report_data(self.database, OPTIONS)
        self.assertEqual([reading.manual for reading in data.readings], [False, True, False])
        for include in (True, False):
            with self.subTest(include_observations=include):
                options = replace(OPTIONS, include_observations=include)
                with patch("bp_app.report_pdf.BaseDocTemplate.build") as build:
                    build_report_pdf(replace(data, options=options), Path(self.folder.name) / "unused.pdf")
                history = next(
                    item for item in build.call_args.args[0]
                    if isinstance(item, Table)
                    and len(item._cellvalues[0]) == (6 if include else 5)
                    and item._cellvalues[0][-1].getPlainText() == "Measurement notes"
                )
                manual = history._cellvalues[2]
                self.assertIn("Manual entry", manual[0].getPlainText())
                if include:
                    self.assertEqual(manual[4].getPlainText(), "Not recorded (manual entry)")
                output = Path(self.folder.name) / f"manual-{include}.pdf"
                build_report_pdf(replace(data, options=options), output)
                self.assertTrue(output.read_bytes().startswith(b"%PDF-"))

    def test_csv_import_provenance_and_missing_observations_in_report(self):
        self.populate()
        save_import(self.database, [
            ImportRow(2, ImportReading(ManualMeasurement(datetime(2026, 1, 1, 10), 125, 82, 67),
                                      None, 1, "Imported note")),
        ])
        data = load_report_data(self.database, OPTIONS)
        reading = data.readings[1]
        self.assertTrue(reading.imported)
        self.assertFalse(reading.manual)
        self.assertFalse(reading.movement_recorded)
        self.assertTrue(reading.heartbeat_recorded)
        self.assertEqual(reading.note, "Imported note")
        with patch("bp_app.report_pdf.BaseDocTemplate.build") as build:
            build_report_pdf(data, Path(self.folder.name) / "unused.pdf")
        history = next(
            item for item in build.call_args.args[0]
            if isinstance(item, Table) and len(item._cellvalues[0]) == 6
            and item._cellvalues[0][-1].getPlainText() == "Measurement notes"
        )
        row = history._cellvalues[2]
        self.assertIn("CSV import", row[0].getPlainText())
        self.assertTrue(any(isinstance(item, Paragraph) and "Movement not recorded" in item.getPlainText()
                            for item in row[4]))
        output = Path(self.folder.name) / "import.pdf"
        build_report_pdf(data, output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))

    def test_report_chart_uses_full_selected_period_and_readable_axes(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        register_report_fonts()
        readings = (
            replace(data.readings[0], timestamp=datetime(2026, 1, 1, 3), systolic=110, diastolic=70, pulse=60),
            replace(data.readings[1], timestamp=datetime(2026, 1, 1, 21), systolic=130, diastolic=80, pulse=80),
        )
        options = replace(OPTIONS, end=date(2026, 1, 1), chart_period="24 Hrs",
                          palette="Protanopia", daily_averages=False)
        daily = replace(data, readings=readings, options=options)
        chart = ReadingChart(daily)
        chart.canv = MagicMock()
        chart.draw()
        labels = [call.args[2] for call in chart.canv.drawString.call_args_list]
        self.assertIn("Blood pressure and pulse", labels)
        self.assertIn("Systolic", labels)
        self.assertIn("Diastolic", labels)
        self.assertIn("Pulse", labels)
        self.assertIn("Systolic range", labels)
        self.assertIn("Diastolic range", labels)
        self.assertIn("mmHg", labels)
        self.assertIn("bpm", labels)
        self.assertIn(colors.HexColor("#D55E00"), [c.args[0] for c in chart.canv.setStrokeColor.call_args_list])
        self.assertTrue(chart.canv.setDash.called)
        empty_chart = ReadingChart(replace(daily, readings=()))
        empty_chart.canv = MagicMock()
        empty_chart.draw()
        empty_labels = [call.args[2] for call in empty_chart.canv.drawString.call_args_list]
        self.assertIn("No readings in this range", empty_labels)
        self.assertIn("Systolic range", empty_labels)
        self.assertIn("Diastolic range", empty_labels)
        hidden_chart = ReadingChart(replace(daily, options=replace(options, show_ranges=False)))
        hidden_chart.canv = MagicMock()
        hidden_chart.draw()
        hidden_labels = [call.args[2] for call in hidden_chart.canv.drawString.call_args_list]
        self.assertNotIn("Systolic range", hidden_labels)
        self.assertNotIn("Diastolic range", hidden_labels)

        monthly = replace(daily, options=replace(options, end=date(2026, 1, 30), chart_period="30 Days"))
        points = report_chart_data(monthly)
        self.assertEqual((len(points.pressure), points.pressure[0].systolic, points.pulse[0].bpm), (1, 120, 70))
        chart = ReadingChart(monthly)
        chart.canv = MagicMock()
        chart.draw()
        labels = [call.args[2] for call in chart.canv.drawString.call_args_list]
        self.assertIn("Blood pressure and pulse", labels)
        with patch("bp_app.report_pdf.BaseDocTemplate.build") as build:
            build_report_pdf(monthly, Path(self.folder.name) / "unused.pdf")
        self.assertEqual(sum(
            isinstance(item, Paragraph) and "Calendar-day means" in item.getPlainText()
            for item in build.call_args.args[0]
        ), 1)
        custom = report_chart_data(replace(monthly, options=replace(monthly.options, chart_period="Custom")))
        self.assertFalse(custom.daily_averages)
        self.assertEqual(len(custom.raw), 2)

        evening = report_chart_data(replace(data, options=replace(OPTIONS, chart_display="Evening Sessions")))
        self.assertEqual([point.systolic for point in evening.raw], [120])

    def test_daily_average_charts_group_filtered_readings_by_calendar_date(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        session_id = data.sessions[0].session_id
        readings = (
            replace(data.readings[0], timestamp=datetime(2026, 1, 1, 8),
                    systolic=100, diastolic=60, pulse=60, session_id=session_id),
            replace(data.readings[0], timestamp=datetime(2026, 1, 1, 20),
                    systolic=140, diastolic=80, pulse=80, session_id=session_id),
            replace(data.readings[1], timestamp=datetime(2026, 1, 2, 8),
                    systolic=160, diastolic=100, pulse=100, session_id=None),
        )
        options = replace(OPTIONS, end=date(2026, 3, 1), chart_period="Custom", line_style="Smoothed Trend Line")
        daily = report_chart_data(replace(data, readings=readings, options=options), daily_averages=True)
        self.assertTrue(daily.daily_averages)
        self.assertEqual([(point.timestamp, point.systolic, point.diastolic, point.reading_count)
                          for point in daily.pressure], [
            (datetime(2026, 1, 1, 12), 120, 70, 2),
            (datetime(2026, 1, 2, 12), 160, 100, 1),
        ])
        self.assertEqual([point.bpm for point in daily.pulse], [70, 100])
        one_day = report_chart_data(
            replace(data, readings=readings, options=replace(options, end=date(2026, 1, 1), chart_period="24 Hrs")),
            daily_averages=True,
        )
        self.assertEqual([(point.systolic, point.reading_count) for point in one_day.pressure], [(120, 2)])
        filtered = report_chart_data(
            replace(data, readings=readings, options=replace(options, chart_display="Evening Sessions")),
            daily_averages=True,
        )
        self.assertEqual([(point.systolic, point.reading_count) for point in filtered.pressure], [(120, 2)])
        self.assertEqual(report_chart_data(replace(data, readings=(), options=options),
                                           daily_averages=True).pressure, ())
        chart = ReadingChart(replace(data, readings=readings, options=replace(options, daily_averages=True)))
        chart.canv = MagicMock()
        with patch("bp_app.report_chart.draw_dashboard_chart") as draw:
            chart.draw()
        self.assertTrue(draw.call_args.args[3].daily_averages)
        self.assertEqual(draw.call_args.args[7], data.targets)
        self.assertEqual(draw.call_args.args[4], DASHBOARD_NORMAL_PALETTE)
        filtered_data = replace(data, readings=readings, options=replace(
            options, daily_averages=False, show_ranges=False, chart_display="Evening Sessions",
        ))
        chart = ReadingChart(filtered_data)
        chart.canv = MagicMock()
        with patch("bp_app.report_chart.draw_dashboard_chart") as draw:
            chart.draw()
        self.assertFalse(draw.call_args.args[3].daily_averages)
        self.assertEqual(len(draw.call_args.args[3].raw), 2)
        self.assertIsNone(draw.call_args.args[7])

    def test_daily_average_chart_labels_calendar_dates_not_measurement_times(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        register_report_fonts()
        for days, period in ((1, "24 Hrs"), (7, "7 Days")):
            with self.subTest(days=days):
                options = replace(OPTIONS, end=date(2026, 1, days), chart_period=period)
                chart = ReadingChart(replace(data, options=replace(options, daily_averages=True)))
                chart.canv = MagicMock()
                chart.draw()
                labels = [call.args[2] for call in chart.canv.drawString.call_args_list]
                self.assertIn("Thu 1 Jan", labels)
                self.assertIn("n=1", labels)
                self.assertNotIn("00:00", labels)

    def test_daily_average_pages_explain_their_basis(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        with patch("bp_app.report_pdf.BaseDocTemplate.build") as build:
            build_report_pdf(data, Path(self.folder.name) / "unused.pdf")
        paragraphs = [item.getPlainText() for item in build.call_args.args[0] if isinstance(item, Paragraph)]
        self.assertIn("Blood pressure and pulse", paragraphs)
        descriptions = [text for text in paragraphs if text.startswith("Calendar-day means")]
        self.assertEqual(len(descriptions), 1)
        self.assertTrue(all("Day 1 is included" in text and "not session or assessment averages" in text
                            for text in descriptions))

    def test_pdf_dashboard_chart_renders_both_axes_and_target_bands(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        register_report_fonts()
        chart = ReadingChart(data)
        chart.canv = MagicMock()
        labels, rectangles = [], []
        original_text = PDFChartCanvas.create_text
        original_rectangle = PDFChartCanvas.create_rectangle

        def capture_text(canvas, x, y, **options):
            labels.append(options.get("tags", ()))
            return original_text(canvas, x, y, **options)

        def capture_rectangle(canvas, x1, y1, x2, y2, **options):
            rectangles.append((x1, x2, options.get("tags", ())))
            return original_rectangle(canvas, x1, y1, x2, y2, **options)

        with patch.object(PDFChartCanvas, "create_text", capture_text), \
             patch.object(PDFChartCanvas, "create_rectangle", capture_rectangle):
            chart.draw()
        self.assertTrue(any("pressure-y-axis-tick" in tags for tags in labels))
        self.assertTrue(any("pulse-y-axis-tick" in tags for tags in labels))
        self.assertEqual(sum("target-band" in tags for _, _, tags in rectangles), 2)
        axis = next((x1, x2) for x1, x2, tags in rectangles if tags == "chart-axis")
        self.assertGreater(axis[1] - axis[0], 500)

    def test_weekly_dashboard_chart_and_accessibility_render_in_pdf(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        readings = (
            replace(data.readings[0], timestamp=datetime(2026, 1, 1, 8)),
            replace(data.readings[0], timestamp=datetime(2026, 1, 2, 8), systolic=130),
            replace(data.readings[1], timestamp=datetime(2026, 1, 3, 8), systolic=140),
        )
        options = replace(
            OPTIONS, end=date(2026, 1, 7), chart_period="7 Days",
            line_style="Hybrid (Raw Dots + Smooth Line)", palette="Dyslexia",
        )
        data = replace(data, readings=readings, options=options)
        register_report_fonts()
        chart = ReadingChart(data)
        chart.canv = MagicMock()
        chart.draw()
        labels = [call.args[2] for call in chart.canv.drawString.call_args_list]
        self.assertIn("Thu 1 Jan", labels)
        self.assertIn("n=1", labels)
        self.assertIn(colors.HexColor("#FAF8F5"), [c.args[0] for c in chart.canv.setFillColor.call_args_list])
        self.assertTrue(chart.canv.setDash.called)
        output = Path(self.folder.name) / "weekly.pdf"
        build_report_pdf(data, output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))

    def test_one_year_limit_and_required_ranges(self):
        self.assertEqual(earliest_report_date(date(2024, 2, 29)), date(2023, 3, 1))
        self.assertEqual(earliest_report_date(date(2025, 2, 28)), date(2024, 2, 29))
        save_personal_details(self.database, PersonalDetailsSnapshot(None, None), PATIENT)
        with self.assertRaisesRegex(ValueError, "ranges in Settings"):
            load_report_data(self.database, OPTIONS)
        with self.assertRaisesRegex(ValueError, "one year"):
            load_report_data(self.database, replace(OPTIONS, start=date(2025, 1, 1)))
        with self.assertRaisesRegex(ValueError, "valid reporting period"):
            load_report_data(self.database, replace(OPTIONS, start=None))
        save_targets(self.database, load_targets(self.database), Targets(100, 140, 60, 90))
        data = load_report_data(self.database, replace(OPTIONS, start=date(2025, 1, 3)))
        with self.assertRaisesRegex(ValueError, "ranges in Settings"):
            build_report_pdf(replace(data, targets=None), Path(self.folder.name) / "missing.pdf")

    def test_real_pdf_has_one_landscape_chart_page_between_portrait_pages(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        output = Path(self.folder.name) / "orientations.pdf"
        chart_pages = []
        original_draw = ReadingChart.draw

        def capture_chart(chart):
            chart_pages.append(chart.canv.getPageNumber())
            original_draw(chart)

        with patch.object(ReadingChart, "draw", capture_chart):
            build_report_pdf(data, output)
        dimensions = [
            (float(width), float(height))
            for width, height in re.findall(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", output.read_bytes())
        ]
        self.assertEqual([width > height for width, height in dimensions], [False, True, False])
        self.assertEqual(chart_pages, [2])
        monthly = replace(data, options=replace(OPTIONS, end=date(2026, 1, 30), chart_period="30 Days"))
        build_report_pdf(monthly, output)
        dimensions = re.findall(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]", output.read_bytes())
        self.assertEqual([float(width) > float(height) for width, height in dimensions],
                         [False, True, False])

    def test_optional_statistics_uses_latest_unfiltered_readings_and_real_pdf(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        readings = tuple(
            replace(data.readings[0], timestamp=datetime(2026, 1, 1, hour),
                    systolic=systolic, diastolic=diastolic, session_id=None)
            for hour, systolic, diastolic in (
                (1, 110, 70), (2, 130, 80), (3, 80, 85), (4, 142, 50), (5, 150, 95),
            )
        )
        options = replace(OPTIONS, include_statistics=True, chart_display="Evening Sessions")
        selected = replace(data, readings=readings, options=options)
        output = Path(self.folder.name) / "statistics.pdf"
        with patch("bp_app.report_pdf.BaseDocTemplate.build") as build:
            build_report_pdf(selected, output)
        story = build.call_args.args[0]
        snapshot = next(item for item in story if isinstance(item, StatisticsSnapshot))
        self.assertEqual([reading[0].hour for reading in snapshot.readings], [2, 3, 4, 5])
        paragraphs = [item.getPlainText() for item in story if isinstance(item, Paragraph)]
        self.assertTrue(any("not a diagnosis" in text for text in paragraphs))
        self.assertTrue(any("135/85" in text and "yellow" in text for text in paragraphs))
        self.assertTrue(any("outside purple" in text for text in paragraphs))
        tables = [item for item in story if isinstance(item, Table)]
        range_values = [
            cell.getPlainText() for item in tables for row in item._cellvalues
            for cell in row if isinstance(cell, Paragraph)
        ]
        self.assertIn("Check", range_values)
        self.assertIn("Low+high", range_values)
        self.assertIn("Home high", range_values)

        captured = []
        original = PDFStatisticsCanvas.create_oval

        def capture(canvas, *coordinates, **kwargs):
            captured.append(kwargs.get("tags", ()))
            return original(canvas, *coordinates, **kwargs)

        with patch.object(PDFStatisticsCanvas, "create_oval", capture):
            build_report_pdf(selected, output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))
        self.assertEqual(sum("point" in tags for tags in captured), 4)
        self.assertEqual(sum("latest" in tags for tags in captured), 1)

        with patch("bp_app.report_pdf.BaseDocTemplate.build") as build:
            build_report_pdf(replace(selected, options=replace(options, include_statistics=False)), output)
        self.assertFalse(any(isinstance(item, StatisticsSnapshot) for item in build.call_args.args[0]))
        build_report_pdf(replace(selected, readings=()), output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))

    def test_pdf_statistics_chart_omits_labels_overlapping_readings(self):
        register_report_fonts()
        snapshot = StatisticsSnapshot(((datetime(2026, 1, 1), 165, 70, 60),))
        snapshot.canv = MagicMock()
        snapshot.draw()
        labels = [call.args[2] for call in snapshot.canv.drawString.call_args_list]
        self.assertNotIn("High", labels)
        self.assertIn("1", labels)
        fills = [call.args[0] for call in snapshot.canv.setFillColor.call_args_list]
        self.assertIn(colors.HexColor("#ef9da8"), fills)
        self.assertIn(colors.HexColor("#8fd2a1"), fills)

    def test_dialog_period_presets_and_one_year_limit(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        icons = (create_calendar_icon(root, "#315d8a"), create_calendar_icon(root, "#999999"))
        dialog = ReportDialog(root, self.database, parse_custom_date, center_window, icons, "Tritanopia")
        self.assertEqual(tuple(dialog.period_box["values"]),
                         ("24 Hrs (today)", "Last 7 days", "Last 30 days", "Custom"))
        for label, days, chart_period in (
            ("24 Hrs (today)", 1, "24 Hrs"), ("Last 7 days", 7, "7 Days"),
            ("Last 30 days", 30, "30 Days"),
        ):
            dialog.period.set(label)
            options = dialog.selected_options()
            self.assertEqual((options.end - options.start).days + 1, days)
            self.assertEqual((options.chart_period, options.palette), (chart_period, "Tritanopia"))
        dialog.period.set("Last 12 months")
        with self.assertRaisesRegex(ValueError, "valid reporting period"):
            dialog.selected_options()
        dialog.period.set("Custom")
        dialog.start.set("01/01/2024")
        dialog.end.set("31/12/2024")
        self.assertEqual(dialog.selected_options().start, date(2024, 1, 1))
        dialog.start.set("01/01/2024")
        dialog.end.set("01/01/2025")
        with self.assertRaisesRegex(ValueError, "one year"):
            dialog.selected_options()
        self.assertTrue(dialog.close())

    def test_real_pdf_escapes_text_rejects_unsupported_glyphs_and_handles_empty_data(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        output = Path(self.folder.name) / "report.pdf"
        build_report_pdf(replace(data, patient=replace(data.patient, name="Test <&> Patient")), output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))
        with self.assertRaisesRegex(ValueError, "cannot display"):
            build_report_pdf(replace(data, patient=replace(data.patient, name="Test \U0001f600")), output)
        with self.assertRaisesRegex(ValueError, "cannot display"):
            build_report_pdf(replace(data, patient=replace(data.patient, name="\u0645\u062d\u0645\u062f")), output)
        with self.assertRaisesRegex(ValueError, "first page"):
            build_report_pdf(replace(data, gp=replace(data.gp, practice_name="Example " * 4000)), output)
        long_event = replace(data.events[0].event, notes="Long patient note. " * 1200)
        build_report_pdf(replace(data, events=(ReportEvent(long_event, "Example drug"),)), output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))
        empty = load_report_data(self.database, replace(OPTIONS, start=date(2030, 1, 1), end=date(2030, 1, 2)))
        build_report_pdf(empty, output)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))
        self.assertEqual(rounded_average([120, 121]), 121)

    def test_body_text_and_observation_icons_are_balanced(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        with patch("bp_app.report_pdf.BaseDocTemplate.build") as build, \
             patch("bp_app.report_pdf.BaseDocTemplate.addPageTemplates") as templates:
            build_report_pdf(data, Path(self.folder.name) / "unused.pdf")
        story = build.call_args.args[0]

        def contents(item):
            yield item
            if isinstance(item, Table):
                for row in item._cellvalues:
                    for cell in row:
                        yield from contents(cell)
            elif isinstance(item, (list, tuple)):
                for part in item:
                    yield from contents(part)

        elements = tuple(contents(story))
        body = [
            item for item in elements
            if isinstance(item, Paragraph) and item.style.name in ("report", "subtitle")
        ]
        font_sizes = {item.style.fontSize for item in body}
        self.assertEqual(len(font_sizes), 1)
        font_size = font_sizes.pop()
        self.assertGreaterEqual(font_size, 9)
        icons = [
            item for item in elements
            if isinstance(item, Image) and Path(item.filename).name in ("arm.png", "heart.png")
        ]
        self.assertTrue(icons)
        self.assertTrue(all(1.5 * font_size <= icon.drawWidth <= 2.5 * font_size for icon in icons))
        chart = ReadingChart(data)
        chart.canv = MagicMock()
        chart.draw()
        self.assertEqual(chart.canv.setFont.call_args.args[1], font_size)
        footer_canvas = MagicMock()
        page_template = templates.call_args.args[0][0]
        page_template.onPage(footer_canvas, SimpleNamespace(page=1, pageTemplate=page_template))
        self.assertEqual(footer_canvas.setFont.call_args.args[1], font_size)

    def test_preview_invalidation_reviewed_save_and_cleanup(self):
        self.populate()
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        icons = (create_calendar_icon(root, "#315d8a"), create_calendar_icon(root, "#999999"))
        dialog = ReportDialog(root, self.database, parse_custom_date, center_window, icons)
        for button in dialog.date_controls[1::2]:
            self.assertEqual(str(button.cget("compound")), "image")
            self.assertEqual(len(button.cget("image")), 3)
            self.assertTrue(button.instate(["disabled"]))
        dialog.period.set("Custom")
        for button in dialog.date_controls[1::2]:
            self.assertTrue(button.instate(["!disabled"]))
        dialog.start.set("01/02/2024")
        dialog.date_controls[1].invoke()
        picker = next(child for child in dialog.winfo_children() if isinstance(child, tk.Toplevel))
        widgets = [picker]
        for widget in widgets:
            widgets.extend(widget.winfo_children())
        next(widget for widget in widgets if widget.winfo_class() == "TButton" and widget.cget("text") == "29").invoke()
        self.assertEqual(dialog.start.get(), "29/02/2024")
        self.assertIs(root.grab_current(), dialog)
        dialog.start.set("01/01/2026")
        dialog.end.set("02/01/2026")
        with patch("bp_app.report_view.os.startfile"):
            dialog.preview()
        self.assertFalse(dialog.selected_options().include_statistics)
        dialog.include_statistics.set(True)
        self.assertIsNone(dialog.preview_bytes)
        self.assertEqual(str(dialog.save_button["state"]), "disabled")
        self.assertTrue(dialog.selected_options().include_statistics)
        with patch("bp_app.report_view.os.startfile"):
            dialog.preview()
        self.assertEqual(str(dialog.save_button["state"]), "normal")
        self.assertTrue(dialog.selected_options().include_observations)
        widgets = [dialog]
        for widget in widgets:
            widgets.extend(widget.winfo_children())
        checkbox = next(
            widget for widget in widgets
            if widget.winfo_class() == "TCheckbutton" and widget.cget("text") == "Include observations"
        )
        checkbox.invoke()
        self.assertIsNone(dialog.preview_bytes)
        self.assertEqual(str(dialog.save_button["state"]), "disabled")
        self.assertFalse(dialog.selected_options().include_observations)
        with patch("bp_app.report_view.os.startfile"):
            dialog.preview()
        self.assertEqual(str(dialog.save_button["state"]), "normal")
        checkbox.invoke()
        self.assertTrue(dialog.selected_options().include_observations)
        self.assertIsNone(dialog.preview_bytes)
        self.assertEqual(str(dialog.save_button["state"]), "disabled")
        with patch("bp_app.report_view.os.startfile"):
            dialog.preview()
        dialog.include_notes.set(False)
        self.assertIsNone(dialog.preview_bytes)
        self.assertEqual(str(dialog.save_button["state"]), "disabled")
        with patch("bp_app.report_view.os.startfile"):
            dialog.preview()
        expected = dialog.preview_bytes
        destination = Path(self.folder.name) / "saved.pdf"
        with patch("bp_app.report_view.messagebox.askyesno", return_value=True), \
             patch("bp_app.report_view.filedialog.asksaveasfilename", return_value=str(destination)), \
             patch("bp_app.report_view.messagebox.showinfo"):
            dialog.save()
        self.assertEqual(destination.read_bytes(), expected)
        previews = tuple(dialog.preview_files)
        self.assertTrue(dialog.close())
        self.assertTrue(all(not path.exists() for path in previews))

    def test_preview_error_and_failed_save_do_not_appear_successful(self):
        self.populate()
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        icons = (create_calendar_icon(root, "#315d8a"), create_calendar_icon(root, "#999999"))
        dialog = ReportDialog(root, self.database, parse_custom_date, center_window, icons)
        with patch("bp_app.report_view.load_report_data", side_effect=ValueError("Invalid patient")), \
             patch("bp_app.report_view.messagebox.showerror") as error:
            dialog.preview()
        error.assert_called_once()
        self.assertIsNone(dialog.preview_bytes)
        self.assertEqual(str(dialog.save_button["state"]), "disabled")
        with patch("bp_app.report_view.os.startfile"):
            dialog.preview()
        destination = Path(self.folder.name) / "existing.pdf"
        destination.write_bytes(b"existing file")
        with patch("bp_app.report_view.messagebox.askyesno", return_value=True), \
             patch("bp_app.report_view.filedialog.asksaveasfilename", return_value=str(destination)), \
             patch("bp_app.report_view.os.replace", side_effect=OSError("disk failure")), \
             patch("bp_app.report_view.messagebox.showerror") as error:
            dialog.save()
        error.assert_called_once()
        self.assertEqual(destination.read_bytes(), b"existing file")
        self.assertFalse(list(Path(self.folder.name).glob(".MeaTabularBP-save-*.tmp")))
        self.assertTrue(dialog.close())

    def test_report_warns_before_previewing_inconsistent_measurements(self):
        self.populate()
        archive_readings(self.database, [("2026-01-01 10:00:00", 80, 100, 65, 0, 0)])
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        icons = (create_calendar_icon(root, "#315d8a"), create_calendar_icon(root, "#999999"))
        dialog = ReportDialog(root, self.database, parse_custom_date, center_window, icons)
        dialog.period.set("Custom")
        dialog.start.set("01/01/2026")
        dialog.end.set("02/01/2026")
        with patch("bp_app.report_view.messagebox.askyesno", return_value=False) as confirm:
            dialog.preview()
        self.assertIn("not a diagnosis", confirm.call_args.args[1])
        self.assertIsNone(dialog.preview_bytes)
        self.assertFalse(preview_root(self.database).exists())
        with (
            patch("bp_app.report_view.messagebox.askyesno", return_value=True),
            patch("bp_app.report_view.os.startfile"),
        ):
            dialog.preview()
        self.assertIsNotNone(dialog.preview_bytes)
        self.assertTrue(dialog.close())


if __name__ == "__main__":
    unittest.main()
