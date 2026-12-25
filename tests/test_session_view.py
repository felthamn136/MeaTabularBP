import gc
import sqlite3
import tempfile
import tkinter as tk
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from bp_app.display import ReadingDisplay
from bp_app.sessions import assign_readings, list_session_readings, load_session_workspace
from bp_app.storage import archive_readings, load_archive


class SessionViewTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.data = Path(self.folder.name)
        self.database = self.data / "readings.sqlite3"
        self.reading = (f"{date.today().isoformat()} 08:00:00", 130, 80, 65, 0, 0)
        archive_readings(self.database, [self.reading])
        self.root = tk.Tk()
        self.root.attributes("-alpha", 0.0)
        self.addCleanup(self.root.destroy)
        self.app = ReadingDisplay(self.root, self.data, self.data, self.database)
        self.root.update()
        self.app.tabs.select(self.app.measurement_sessions)
        self.root.update()
        self.view = self.app.measurement_sessions

    def test_create_assign_finish_resume_reassign_and_refresh_dashboard(self):
        self.assertEqual(self.app.tabs.tab(self.view, "state"), "normal")
        self.assertGreater(self.view.sessions_table.winfo_height(), 1)
        self.view.session_date.set("not a date")
        with patch("bp_app.session_view.messagebox.showerror") as error:
            self.view.start_button.invoke()
        error.assert_called_once()
        self.assertEqual(len(load_session_workspace(self.database)[0]), 0)

        self.view.session_date.set(date.today().strftime("%d/%m/%Y"))
        self.view.start_button.invoke()
        self.root.update()
        morning = int(self.view.sessions_table.selection()[0])
        reading = str(next(iter(self.view.readings)))
        self.view.readings_table.selection_set(reading)
        self.view.assign_button.invoke()
        self.root.update()
        self.assertEqual(len(list_session_readings(self.database, "morning")), 1)
        self.assertIn("Single reading", self.view.summary_table.item(str(morning), "values")[-1])

        self.view.finish_button.invoke()
        self.root.update()
        self.assertEqual(self.view.sessions[morning].status, "completed")
        with patch("bp_app.session_view.messagebox.showerror") as error:
            self.view.unassign_button.invoke()
        error.assert_called_once()
        self.assertEqual(len(list_session_readings(self.database, "morning")), 1)
        self.view.resume_button.invoke()
        self.view.unassign_button.invoke()
        self.assertEqual(len(list_session_readings(self.database, "morning")), 0)
        self.view.assign_button.invoke()
        self.assertEqual(len(list_session_readings(self.database, "morning")), 1)

        self.view.period.set("Evening")
        self.view.start_button.invoke()
        self.root.update()
        evening = int(self.view.sessions_table.selection()[0])
        self.view.readings_table.selection_set(reading)
        with patch("bp_app.session_view.messagebox.askyesno", return_value=False) as confirm:
            self.view.assign_button.invoke()
        confirm.assert_called_once()
        self.assertEqual(len(list_session_readings(self.database, "morning")), 1)
        with patch("bp_app.session_view.messagebox.askyesno", return_value=True):
            self.view.assign_button.invoke()
        self.assertEqual(len(list_session_readings(self.database, "morning")), 0)
        self.assertEqual(len(list_session_readings(self.database, "evening")), 1)
        self.assertEqual(self.view.readings[int(reading)].session_id, evening)
        self.assertEqual(len(load_archive(self.database)), 1)

        self.app.tabs.select(self.app.dashboard)
        self.root.update()
        dashboard = self.app.dashboard
        dashboard.chart_display.set("Evening Sessions")
        dashboard.chart_display.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertEqual(dashboard.chart_data.reading_count, 1)

    def test_calendar_icon_selects_session_date(self):
        button = self.view.calendar_button
        self.assertEqual(str(button.cget("compound")), "image")
        self.assertEqual(len(button.cget("image")), 3)
        self.assertEqual(
            button.winfo_rootx() - self.view.date_entry.winfo_rootx() - self.view.date_entry.winfo_width(), 8,
        )
        self.view.session_date.set("01/02/2024")
        button.invoke()
        self.app.date_picker.day_buttons[29].invoke()
        self.assertEqual(self.view.session_date.get(), "29/02/2024")

    def test_load_failure_blocks_changes_until_refresh_succeeds(self):
        with (
            patch("bp_app.session_view.load_session_workspace", side_effect=sqlite3.DatabaseError("unavailable")),
            patch("bp_app.session_view.messagebox.showerror") as error,
        ):
            self.assertFalse(self.view.refresh())
            error.assert_called_once()
        with patch("bp_app.session_view.messagebox.showerror") as error:
            self.view.start_button.invoke()
        error.assert_called_once()
        self.assertEqual(len(load_session_workspace(self.database)[0]), 0)
        self.assertTrue(self.view.refresh())
        self.view.start_button.invoke()
        self.assertEqual(len(load_session_workspace(self.database)[0]), 1)

    def test_assigned_session_date_uses_day_month_year(self):
        reading = str(next(iter(self.view.readings)))
        self.assertEqual(self.view.readings_table.item(reading, "values")[-1], "Unclassified")
        self.view.session_date.set("01/02/2026")
        self.view.start_button.invoke()
        session_id = self.view.sessions_table.selection()[0]
        self.view.readings_table.selection_set(reading)
        self.view.assign_button.invoke()
        self.assertEqual(
            self.view.readings_table.item(reading, "values")[-1],
            f"#{session_id} - 01/02/2026 Morning",
        )

    def test_delete_confirmation_unclassifies_and_updates_dashboard(self):
        with patch("bp_app.session_view.messagebox.showerror") as error:
            self.view.delete_button.invoke()
        error.assert_called_once()
        self.view.start_button.invoke()
        self.root.update()
        session_id = self.view.sessions_table.selection()[0]
        reading = str(next(iter(self.view.readings)))
        self.view.readings_table.selection_set(reading)
        self.view.assign_button.invoke()
        self.view.finish_button.invoke()
        self.root.update()
        with patch("bp_app.session_view.messagebox.askyesno", return_value=False) as confirm:
            self.view.delete_button.invoke()
        self.assertIn("unclassified", confirm.call_args.args[1])
        self.assertIn(int(session_id), self.view.sessions)
        with patch("bp_app.session_view.messagebox.askyesno", return_value=True):
            self.view.delete_button.invoke()
        self.root.update()
        self.assertFalse(self.view.sessions_table.exists(session_id))
        self.assertFalse(self.view.summary_table.exists(session_id))
        self.assertEqual(self.view.readings_table.item(reading, "values")[-1], "Unclassified")
        self.assertEqual(len(load_archive(self.database)), 1)
        self.app.tabs.select(self.app.dashboard)
        self.root.update()
        self.app.dashboard.chart_display.set("Morning Sessions")
        self.app.dashboard.chart_display.event_generate("<<ComboboxSelected>>")
        self.assertEqual(self.app.dashboard.chart_data.reading_count, 0)

    def test_delete_rejects_stale_session_after_an_assignment(self):
        self.view.start_button.invoke()
        self.root.update()
        session_id = int(self.view.sessions_table.selection()[0])
        assign_readings(self.database, session_id, [self.reading[0]])
        with (
            patch("bp_app.session_view.messagebox.askyesno", return_value=True),
            patch("bp_app.session_view.messagebox.showerror") as error,
        ):
            self.view.delete_button.invoke()
        self.assertIn("Refresh", error.call_args.args[1])
        sessions, readings = load_session_workspace(self.database)
        self.assertEqual(sessions[0].session_id, session_id)
        self.assertEqual(readings[0].session_id, session_id)
