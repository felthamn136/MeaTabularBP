import gc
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
from reportlab.pdfbase import pdfmetrics

from bp_app.display import center_window, create_calendar_icon, parse_custom_date
from bp_app.gp_details import GPDetails, GPDetailsSnapshot, save_gp_details
from bp_app.medications import EventInput, MedicationInput, load_medication_workspace, save_medication, save_medication_event
from bp_app.manual_entry import ManualMeasurement, save_manual_measurements
from bp_app.notes import load_note, save_note
from bp_app.personal_details import PersonalDetails, PersonalDetailsSnapshot, save_personal_details
from bp_app.report_data import ReportEvent, ReportOptions, load_report_data
from bp_app.report_pdf import BODY_FONT_SIZE, FONT, ReadingChart, build_report_pdf, register_report_fonts, rounded_average
from bp_app.report_view import ReportDialog
from bp_app.schema import connect_database
from bp_app.sessions import assign_readings, create_session
from bp_app.storage import archive_readings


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
            with patch("bp_app.report_pdf.SimpleDocTemplate.build") as build:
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

        with patch("bp_app.report_pdf.SimpleDocTemplate.build") as build:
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
                with patch("bp_app.report_pdf.SimpleDocTemplate.build") as build:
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

    def test_report_chart_uses_full_selected_period_and_readable_axes(self):
        self.populate()
        data = load_report_data(self.database, OPTIONS)
        register_report_fonts()
        readings = (
            replace(data.readings[0], timestamp=datetime(2026, 1, 1, 3)),
            replace(data.readings[1], timestamp=datetime(2026, 1, 1, 21)),
        )
        chart = ReadingChart(readings, start=date(2026, 1, 1), end=date(2026, 1, 1))
        chart.canv = MagicMock()
        chart.draw()
        labels = [call.args[2] for call in chart.canv.drawCentredString.call_args_list]
        self.assertEqual(labels, ["00:00", "04:00", "08:00", "12:00", "16:00", "20:00", "24:00", "Time"])
        circles = [call.args for call in chart.canv.circle.call_args_list]
        first, second = circles[:2]
        left, _, right, _ = chart.canv.line.call_args_list[0].args
        self.assertAlmostEqual(second[0] - first[0], (right - left) * 18 / 24, places=4)
        scale_labels = [call.args[2] for call in chart.canv.drawRightString.call_args_list]
        self.assertTrue(all(label.endswith(" mmHg") for label in scale_labels))
        numeric_labels = [int(label.split()[0]) for label in scale_labels]
        self.assertLess(min(numeric_labels), 71)
        self.assertGreater(max(numeric_labels), 121)
        pulse_chart = ReadingChart(readings, pulse=True, start=date(2026, 1, 1), end=date(2026, 1, 1))
        pulse_chart.canv = MagicMock()
        pulse_chart.draw()
        self.assertTrue(all(
            call.args[2].endswith(" bpm") for call in pulse_chart.canv.drawRightString.call_args_list
        ))

        chart = ReadingChart(readings, start=date(2026, 1, 1), end=date(2026, 1, 30))
        chart.canv = MagicMock()
        chart.draw()
        labels = [call.args[2] for call in chart.canv.drawCentredString.call_args_list]
        self.assertEqual(labels, ["01/01", "05/01", "10/01", "15/01", "20/01", "25/01", "30/01", "Date"])
        circles = [call.args for call in chart.canv.circle.call_args_list]
        self.assertLess(circles[1][0] - circles[0][0], 15)

        readings = (
            replace(readings[0], timestamp=datetime(2026, 2, 10, 3)),
            replace(readings[1], timestamp=datetime(2026, 2, 11, 21)),
        )
        chart = ReadingChart(readings, start=date(2026, 1, 31), end=date(2026, 3, 3))
        chart.canv = MagicMock()
        chart.draw()
        labels = [call.args for call in chart.canv.drawCentredString.call_args_list if call.args[1] == 15]
        for left, right in zip(labels, labels[1:]):
            left_edge = left[0] + pdfmetrics.stringWidth(left[2], FONT, BODY_FONT_SIZE) / 2
            right_edge = right[0] - pdfmetrics.stringWidth(right[2], FONT, BODY_FONT_SIZE) / 2
            self.assertLess(left_edge, right_edge)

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
        with patch("bp_app.report_pdf.SimpleDocTemplate.build") as build:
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
        chart = ReadingChart(data.readings)
        chart.canv = MagicMock()
        chart.draw()
        self.assertEqual(chart.canv.setFont.call_args.args[1], font_size)
        footer_canvas = MagicMock()
        build.call_args.kwargs["onFirstPage"](footer_canvas, SimpleNamespace(page=1))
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


if __name__ == "__main__":
    unittest.main()
