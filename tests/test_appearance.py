import gc
import json
import tempfile
import tkinter as tk
import unittest
from datetime import date
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

from PIL import Image, ImageChops, ImageTk

from bp_app.appearance import (
    DARK_BACKGROUND, DARK_DISABLED, DARK_SELECT, DARK_SURFACE, DARK_TEXT, DARK_THEME, load_dark_mode, save_dark_mode,
)
from bp_app.branding import set_application_icon
from bp_app.dashboard import WrappingFrame
from bp_app.date_picker import DatePicker
from bp_app.display import ReadingDisplay
from bp_app.medication_view import EventDialog, MedicationDialog


def contrast(first, second):
    def luminance(color):
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
        return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def tab_images(notebook, tab):
    return tuple(map(str, notebook.tk.splitlist(notebook.tab(tab, "image"))))


class ApplicationIconTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_application_icon_uses_supplied_artwork_for_window_and_children(self):
        with patch.object(self.root, "iconphoto", wraps=self.root.iconphoto) as iconphoto:
            set_application_icon(self.root)
        iconphoto.assert_called_once_with(True, *self.root._application_icons)
        icon = next(image for image in self.root._application_icons if image.width() == 64)
        displayed = ImageTk.getimage(icon).convert("RGB")
        path = Path(__file__).resolve().parent.parent / "bp_app" / "assets" / "mea_tabula_application_icon.png"
        with Image.open(path) as source:
            expected = source.convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS).convert("RGB")
        self.assertIsNone(ImageChops.difference(displayed, expected).getbbox())

    def test_missing_application_icon_is_reported_without_blocking_startup(self):
        with (
            patch("bp_app.branding.Image.open", side_effect=OSError("icon unavailable")),
            patch("bp_app.branding.messagebox.showwarning") as warning,
        ):
            set_application_icon(self.root)
        warning.assert_called_once()
        self.assertIn("icon unavailable", warning.call_args.args[1])


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name)
        self.database = self.path / "readings.sqlite3"
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.app = ReadingDisplay(self.root, self.path, self.path, self.database)

    def assert_navigation_icons(self, app, dark):
        for tab in app.tabs.tabs():
            self.assertEqual(str(app.tabs.tab(tab, "compound")), "left")
            self.assertEqual(tab_images(app.tabs, tab), (str(app.tab_icons[tab][dark]),))
        self.assertEqual(app.help_button.cget("text"), "Help")
        self.assertEqual(str(app.help_button.cget("compound")), "image")
        self.assertEqual(tuple(map(str, app.help_button.tk.splitlist(app.help_button.cget("image")))),
                         (str(app.help_icons[dark]),))

    def test_navigation_icons_follow_appearance_and_preserve_selection(self):
        self.assertEqual(
            [self.app.tabs.tab(tab, "text") for tab in self.app.tabs.tabs()],
            ["Dashboard", "Measurement History", "Measurement Sessions", "Statistics",
             "Medication Register", "Settings", "Device Setup", "About"],
        )
        self.assert_navigation_icons(self.app, False)
        self.app.tabs.select(self.app.history_tab)
        self.app.settings.dark_mode_button.invoke()
        self.assert_navigation_icons(self.app, True)
        self.assertEqual(self.app.tabs.select(), self.app.history_tab)
        self.app.settings.dark_mode_button.invoke()
        self.assert_navigation_icons(self.app, False)

    def test_about_tab_displays_information_in_both_themes(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.app.tabs.select(self.app.about)
        for dark in (False, True):
            if dark:
                self.app.settings.dark_mode_button.invoke()
            for geometry in ("1280x720", "800x600"):
                with self.subTest(dark=dark, geometry=geometry):
                    self.root.geometry(geometry)
                    self.root.update()
                    widgets = [self.app.about]
                    for widget in widgets:
                        widgets.extend(widget.winfo_children())
                    labels = [widget for widget in widgets if isinstance(widget, ttk.Label)]
                    texts = {label.cget("text") for label in labels}
                    version = (Path(__file__).resolve().parent.parent / "bp_app" / "assets" /
                               "app_version.txt").read_text(encoding="ascii").strip()
                    self.assertTrue({
                        "About Mea Tabula", "Mea Tabula", version,
                        "Mea Tabula helps you record, store and report your home blood pressure readings "
                        "in one easy-to-use application.",
                        "Designed by Neil Feltham and developed with AI assistance.",
                        "For record keeping and information only; not a substitute for professional medical advice.",
                    }.issubset(texts))
                    self.assertTrue(all(label.winfo_ismapped() for label in labels))
                    for label in labels:
                        self.assertLessEqual(label.winfo_rootx() + label.winfo_width(),
                                             self.app.about.winfo_rootx() + self.app.about.winfo_width())
                        self.assertLessEqual(label.winfo_rooty() + label.winfo_height(),
                                             self.app.about.winfo_rooty() + self.app.about.winfo_height())
                    self.assertEqual(
                        ttk.Style(self.root).lookup("DashboardCard.TFrame", "background"),
                        DARK_SURFACE if dark else "#ffffff",
                    )

    def test_shared_graphic_and_compact_dashboard_in_both_modes(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.update()
        self.assertEqual((self.root.winfo_width(), self.root.winfo_height()), (1280, 720))
        dashboard = self.app.dashboard
        image = ImageTk.getimage(dashboard.brand_image).convert("RGB")
        source_path = Path(__file__).resolve().parent.parent / "bp_app" / "assets" / "mea_tabula_dashboard.png"
        with Image.open(source_path) as source:
            self.assertLess(image.width, source.width)
            source = source.convert("RGBA")
            nearest = source.crop(source.getbbox()).resize(image.size, Image.Resampling.NEAREST).convert("RGB")
        self.assertIsNotNone(ImageChops.difference(image, nearest).getbbox())
        self.assertGreater(image.width, 64)
        self.assertTrue(self.root.tk.call(str(dashboard.brand_image), "transparency", "get", 0, 0))
        for geometry in ("1280x720", "800x600"):
            self.root.geometry(geometry)
            self.root.update()
            self.assertTrue(self.app.brand_title.winfo_ismapped())
            self.assertTrue(dashboard.accessibility.winfo_ismapped())
            self.assertGreaterEqual(dashboard.chart.winfo_height(), 200)
            self.assertTrue(dashboard.chart.find_withtag("chart-axis"))
        self.app.settings.dark_mode_button.invoke()
        self.root.update()
        style = ttk.Style(self.root)
        self.assertEqual(style.lookup("TLabel", "background"), style.lookup("TFrame", "background"))
        self.assertTrue(self.app.brand_title.winfo_ismapped())

    def test_missing_dashboard_graphic_is_reported_without_blocking_app(self):
        with (
            patch("bp_app.dashboard.Image.open", side_effect=OSError("graphic unavailable")),
            patch("bp_app.dashboard.messagebox.showwarning") as warning,
        ):
            other = tk.Tk()
            other.withdraw()
            self.addCleanup(other.destroy)
            app = ReadingDisplay(other, self.path, self.path, self.path / "other.sqlite3")
        warning.assert_called_once()
        self.assertIn("graphic unavailable", warning.call_args.args[1])
        self.assertIsNone(app.dashboard.brand_image)
        self.assertEqual(app.tabs.select(), str(app.dashboard))

    def test_dashboard_wraps_controls_and_gives_chart_more_space(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        dashboard = self.app.dashboard
        buttons = (
            dashboard.sync_button, dashboard.manual_entry_button, dashboard.statistics_button,
            dashboard.import_csv_button, dashboard.refresh_button, dashboard.report_button,
            dashboard.assessment_button, dashboard.monitoring_protocol_button,
        )
        for geometry, min_chart_height in (("1280x720", 420), ("800x600", 230)):
            with self.subTest(geometry=geometry):
                self.root.geometry(geometry)
                self.root.update()
                self.assertGreaterEqual(dashboard.chart.winfo_height(), min_chart_height)
                self.assertTrue(all(button.winfo_ismapped() for button in buttons))
                widgets = [dashboard]
                for widget in widgets:
                    widgets.extend(widget.winfo_children())
                for frame in (widget for widget in widgets if isinstance(widget, WrappingFrame)
                              and widget.winfo_ismapped()):
                    items = [item for item in frame.items if item.winfo_ismapped()]
                    for item in items:
                        self.assertGreaterEqual(item.winfo_x(), 0)
                        self.assertGreaterEqual(item.winfo_y(), 0)
                        self.assertLessEqual(item.winfo_x() + item.winfo_width(), frame.winfo_width())
                        self.assertLessEqual(item.winfo_y() + item.winfo_height(), frame.winfo_height())
                        self.assertGreaterEqual(item.winfo_width(), item.winfo_reqwidth())
                    for index, first in enumerate(items):
                        for second in items[index + 1:]:
                            self.assertTrue(
                                first.winfo_x() + first.winfo_width() <= second.winfo_x()
                                or second.winfo_x() + second.winfo_width() <= first.winfo_x()
                                or first.winfo_y() + first.winfo_height() <= second.winfo_y()
                                or second.winfo_y() + second.winfo_height() <= first.winfo_y()
                            )
                self.assertFalse(dashboard.custom_dates.winfo_manager())
                dashboard.period.set("Custom")
                dashboard.period.event_generate("<<ComboboxSelected>>")
                self.root.update()
                self.assertTrue(all(control.winfo_ismapped() for control in dashboard.date_controls))
                self.assertTrue(dashboard.apply_button.winfo_ismapped())
                dashboard.period.set("7 Days")
                dashboard.period.event_generate("<<ComboboxSelected>>")
                self.root.update()
                self.assertFalse(dashboard.custom_dates.winfo_manager())

    def test_history_cards_and_custom_controls_fit_in_both_themes(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        app = self.app
        app.tabs.select(app.history_tab)
        style = ttk.Style(self.root)
        for dark in (False, True):
            if dark:
                app.settings.dark_mode_button.invoke()
            for geometry in ("1280x720", "800x600"):
                with self.subTest(dark=dark, geometry=geometry):
                    self.root.geometry(geometry)
                    app.range_dropdown.set("All Readings")
                    app.range_dropdown.event_generate("<<ComboboxSelected>>")
                    self.root.update()
                    self.assertFalse(app.history_custom_dates.winfo_manager())
                    history = self.root.nametowidget(app.history_tab)
                    filters = app.range_dropdown.master.master.master
                    self.assertGreaterEqual(filters.winfo_width(), history.winfo_width() - 20)
                    self.assertLess(filters.winfo_height(), app.dashboard.brand_image.height())
                    widgets = [history]
                    for widget in widgets:
                        widgets.extend(widget.winfo_children())
                    self.assertFalse(any(
                        isinstance(widget, ttk.Label) and str(widget.cget("image")) == str(app.dashboard.brand_image)
                        for widget in widgets
                    ))
                    self.assertEqual(app.table.cget("style"), "History.Treeview")
                    self.assertEqual(style.lookup("History.Treeview", "background"),
                                     style.lookup("DashboardCard.TFrame", "background"))
                    self.assertGreaterEqual(app.table.winfo_height(), 150)
                    app.range_dropdown.set("Custom")
                    app.range_dropdown.event_generate("<<ComboboxSelected>>")
                    app.active_range_text.set("Active: 01/01/2020 - 31/12/2026")
                    app.selected_details.set(
                        "01/01/2026 10:00:00   |   120/80 mmHg   |   Pulse: 70 bpm   |   "
                        "Movement flag: 0   |   Irregular heartbeat flag: 0   |   "
                        "Check values: Verify the original; this is not a diagnosis."
                    )
                    self.root.update()
                    controls = (app.from_entry, app.from_calendar_button, app.to_entry,
                                app.to_calendar_button, app.apply_button, app.note_entry,
                                app.note_save_button, app.note_cancel_button, app.note_delete_button)
                    for widget in controls:
                        self.assertTrue(widget.winfo_ismapped(), str(widget))
                        self.assertGreaterEqual(widget.winfo_rootx(), history.winfo_rootx())
                        self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(),
                                             history.winfo_rootx() + history.winfo_width())
                        self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                             history.winfo_rooty() + history.winfo_height())
                    for frame in (app.range_dropdown.master.master, app.history_custom_dates):
                        items = [item for item in frame.items if item.winfo_ismapped()]
                        for item in items:
                            self.assertLessEqual(item.winfo_x() + item.winfo_width(), frame.winfo_width())
                            self.assertLessEqual(item.winfo_y() + item.winfo_height(), frame.winfo_height())
                            self.assertGreaterEqual(item.winfo_width(), item.winfo_reqwidth())
                    self.assertGreaterEqual(app.table.winfo_height(), 100)

    def test_sessions_layout_fits_and_uses_dashboard_styles(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        app = self.app
        view = app.measurement_sessions
        app.tabs.select(view)
        for dark in (False, True):
            if dark:
                app.settings.dark_mode_button.invoke()
            for geometry in ("1280x720", "800x600"):
                with self.subTest(dark=dark, geometry=geometry):
                    self.root.geometry(geometry)
                    self.root.update()
                    widgets = [view]
                    for widget in widgets:
                        widgets.extend(widget.winfo_children())
                    self.assertFalse(any(
                        isinstance(widget, ttk.Label) and str(widget.cget("image")) == str(app.dashboard.brand_image)
                        for widget in widgets
                    ))
                    for table in (view.sessions_table, view.readings_table, view.summary_table):
                        self.assertEqual(table.cget("style"), "History.Treeview")
                        self.assertTrue(table.winfo_ismapped())
                        self.assertGreaterEqual(table.winfo_height(), 50)
                        self.assertLessEqual(table.winfo_rooty() + table.winfo_height(),
                                             view.winfo_rooty() + view.winfo_height())
                        self.assertTrue(all(
                            child.winfo_ismapped() for child in table.master.winfo_children()
                            if isinstance(child, ttk.Scrollbar)
                        ))
                    for widget in widgets:
                        if not isinstance(widget, (ttk.Button, ttk.Combobox, ttk.Entry)):
                            continue
                        self.assertTrue(widget.winfo_ismapped(), str(widget))
                        self.assertGreaterEqual(widget.winfo_rootx(), view.winfo_rootx())
                        self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(),
                                             view.winfo_rootx() + view.winfo_width())
                        self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                             view.winfo_rooty() + view.winfo_height())
                    for frame in (widget for widget in widgets if isinstance(widget, WrappingFrame)):
                        for item in frame.items:
                            self.assertLessEqual(item.winfo_x() + item.winfo_width(), frame.winfo_width())
                            self.assertLessEqual(item.winfo_y() + item.winfo_height(), frame.winfo_height())
                            self.assertGreaterEqual(item.winfo_width(), item.winfo_reqwidth())
                        for index, first in enumerate(frame.items):
                            for second in frame.items[index + 1:]:
                                self.assertTrue(
                                    first.winfo_x() + first.winfo_width() <= second.winfo_x()
                                    or second.winfo_x() + second.winfo_width() <= first.winfo_x()
                                    or first.winfo_y() + first.winfo_height() <= second.winfo_y()
                                    or second.winfo_y() + second.winfo_height() <= first.winfo_y()
                                )

    def test_statistics_cards_fit_in_both_themes(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        app = self.app
        view = app.statistics
        app.tabs.select(view)
        for dark in (False, True):
            if dark:
                app.settings.dark_mode_button.invoke()
            for geometry in ("1280x720", "800x600"):
                with self.subTest(dark=dark, geometry=geometry):
                    self.root.geometry(geometry)
                    self.root.update()
                    view.period_text.set("Selected period: 01/01/2020 - 31/12/2026")
                    for values in view.values.values():
                        for variable, unit in values:
                            variable.set(f"150 {unit}")
                    self.root.update()
                    widgets = [view]
                    for widget in widgets:
                        widgets.extend(widget.winfo_children())
                    self.assertFalse(any(
                        isinstance(widget, ttk.Label)
                        and str(app.dashboard.brand_image) in widget.tk.splitlist(widget.cget("image"))
                        for widget in widgets
                    ))
                    self.assertEqual(view.cget("style"), "Dashboard.TFrame")
                    value_names = {str(variable) for values in view.values.values() for variable, _ in values}
                    labels = [widget for widget in widgets if isinstance(widget, ttk.Label)
                              and str(widget.cget("textvariable")) in value_names]
                    self.assertEqual(len(labels), 9)
                    for label in labels:
                        self.assertTrue(label.winfo_ismapped())
                        self.assertEqual(label.cget("style"), "DashboardCard.TLabel")
                        self.assertGreaterEqual(label.winfo_width(), label.winfo_reqwidth())
                        self.assertLessEqual(label.winfo_rootx() + label.winfo_width(),
                                             view.winfo_rootx() + view.winfo_width())
                        self.assertLessEqual(label.winfo_rooty() + label.winfo_height(),
                                             view.winfo_rooty() + view.winfo_height())
                    for index, first in enumerate(labels):
                        for second in labels[index + 1:]:
                            self.assertTrue(
                                first.winfo_rootx() + first.winfo_width() <= second.winfo_rootx()
                                or second.winfo_rootx() + second.winfo_width() <= first.winfo_rootx()
                                or first.winfo_rooty() + first.winfo_height() <= second.winfo_rooty()
                                or second.winfo_rooty() + second.winfo_height() <= first.winfo_rooty()
                            )
                    summary = next(widget for widget in widgets if isinstance(widget, WrappingFrame))
                    for item in summary.items:
                        self.assertTrue(item.winfo_ismapped())
                        self.assertLessEqual(item.winfo_x() + item.winfo_width(), summary.winfo_width())
                        self.assertLessEqual(item.winfo_y() + item.winfo_height(), summary.winfo_height())

    def test_medication_register_layout_fits_and_uses_dashboard_styles(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        app = self.app
        view = app.medication_register
        app.tabs.select(view)
        for dark in (False, True):
            if dark:
                app.settings.dark_mode_button.invoke()
            for geometry in ("1280x720", "800x600"):
                with self.subTest(dark=dark, geometry=geometry):
                    self.root.geometry(geometry)
                    self.root.update()
                    view.status.set("Could not refresh medication records; displayed entries may be out of date.")
                    self.root.update()
                    widgets = [view]
                    for widget in widgets:
                        widgets.extend(widget.winfo_children())
                    self.assertFalse(any(
                        isinstance(widget, ttk.Label)
                        and str(app.dashboard.brand_image) in widget.tk.splitlist(widget.cget("image"))
                        for widget in widgets
                    ))
                    self.assertEqual(view.cget("style"), "Dashboard.TFrame")
                    guidance = [widget for widget in widgets if isinstance(widget, ttk.Label) and widget.cget("text") in (
                        "Record prescribed information only. No treatment or dosage advice is provided.",
                        "No entry does not mean a missed dose or non-compliance. Entries are not independently verified.",
                    )]
                    self.assertEqual(len(guidance), 2)
                    for label in guidance:
                        self.assertTrue(label.winfo_ismapped())
                        self.assertGreaterEqual(label.winfo_height(), label.winfo_reqheight())
                        self.assertLessEqual(label.winfo_rootx() + label.winfo_width(),
                                             view.winfo_rootx() + view.winfo_width())
                    for table in (view.medication_table, view.event_table):
                        self.assertEqual(table.cget("style"), "History.Treeview")
                        self.assertTrue(table.winfo_ismapped())
                        self.assertGreaterEqual(table.winfo_height(), 100)
                        self.assertGreaterEqual(table.master.master.winfo_width(), view.winfo_width() - 20)
                        self.assertLessEqual(table.winfo_rooty() + table.winfo_height(),
                                             view.winfo_rooty() + view.winfo_height())
                        scrollbars = [child for child in table.master.winfo_children()
                                      if isinstance(child, ttk.Scrollbar)]
                        self.assertEqual(len(scrollbars), 2)
                        self.assertTrue(all(child.winfo_ismapped() for child in scrollbars))
                    for button in (widget for widget in widgets if isinstance(widget, ttk.Button)):
                        self.assertTrue(button.winfo_ismapped())
                        self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                             view.winfo_rootx() + view.winfo_width())
                        self.assertLessEqual(button.winfo_rooty() + button.winfo_height(),
                                             view.winfo_rooty() + view.winfo_height())
                    for frame in (widget for widget in widgets if isinstance(widget, WrappingFrame)):
                        for item in frame.items:
                            self.assertLessEqual(item.winfo_x() + item.winfo_width(), frame.winfo_width())
                            self.assertLessEqual(item.winfo_y() + item.winfo_height(), frame.winfo_height())
                            self.assertGreaterEqual(item.winfo_width(), item.winfo_reqwidth())
                        for index, first in enumerate(frame.items):
                            for second in frame.items[index + 1:]:
                                self.assertTrue(
                                    first.winfo_x() + first.winfo_width() <= second.winfo_x()
                                    or second.winfo_x() + second.winfo_width() <= first.winfo_x()
                                    or first.winfo_y() + first.winfo_height() <= second.winfo_y()
                                    or second.winfo_y() + second.winfo_height() <= first.winfo_y()
                                )

    def test_settings_cards_are_responsive_and_scrollable_in_both_themes(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        app = self.app
        app.tabs.select(app.settings)
        settings = app.settings
        self.assertFalse(hasattr(settings, "brand_label"))
        advisory = next(widget for widget in settings.gp_details.winfo_children()
                        if widget.winfo_class() == "TLabel" and "Before emailing" in widget.cget("text"))
        controls = (
            settings.backup_button, *settings.personal_details.entries, settings.personal_details.save_button,
            *settings.gp_details.entries, settings.gp_details.save_button, advisory,
            *settings.entries, settings.save_button, settings.automatic_frame,
        )
        for dark in (False, True):
            if settings.dark_mode.get() != dark:
                settings.dark_mode_button.invoke()
            for geometry in ("1280x720", "800x600"):
                with self.subTest(dark=dark, geometry=geometry):
                    self.root.geometry(geometry)
                    self.root.update()
                    self.assertEqual(settings.personal_details.cget("style"), "SettingsCard.TLabelframe")
                    self.assertEqual(settings.gp_details.cget("style"), "SettingsCard.TLabelframe")
                    self.assertEqual(settings.automatic_frame.cget("style"), "SettingsCard.TLabelframe")
                    self.assertEqual(ttk.Style(self.root).lookup("SettingsCard.TLabelframe", "background"),
                                     DARK_SURFACE if dark else "#ffffff")
                    self.assertEqual(settings.compact, geometry == "800x600")
                    canvas = settings.canvas
                    canvas.yview_moveto(0)
                    self.root.update()
                    if canvas.yview()[1] < 1:
                        settings.personal_details.entries[0].event_generate("<MouseWheel>", delta=-120)
                        self.root.update()
                        self.assertGreater(canvas.yview()[0], 0)
                    for control in controls:
                        control.event_generate("<FocusIn>")
                        self.root.update()
                        self.assertGreaterEqual(control.winfo_rootx(), canvas.winfo_rootx())
                        self.assertLessEqual(control.winfo_rootx() + control.winfo_width(),
                                             canvas.winfo_rootx() + canvas.winfo_width())
                        self.assertGreaterEqual(control.winfo_rooty(), canvas.winfo_rooty())
                        self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                             canvas.winfo_rooty() + canvas.winfo_height())

    def test_device_settings_cards_fit_in_both_themes(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        app = self.app
        tab = next(tab for tab in app.tabs.tabs() if app.tabs.tab(tab, "text") == "Device Setup")
        app.tabs.select(tab)
        frame = self.root.nametowidget(tab)
        self.assertFalse(hasattr(app, "device_brand_label"))
        app.device_name.set("W" * 248)
        app.device_status.set(
            "No nearby devices found. Check Bluetooth and transfer mode, then search again or enter an address."
        )
        controls = (app.model_dropdown, app.scan_button, app.nearby_dropdown, app.address_entry,
                    app.forget_device_button, app.folder_entry, app.browse_button, app.download_button)
        for dark in (False, True):
            if app.settings.dark_mode.get() != dark:
                app.settings.dark_mode_button.invoke()
            for geometry in ("1280x720", "800x600"):
                with self.subTest(dark=dark, geometry=geometry):
                    self.root.geometry(geometry)
                    self.root.update()
                    self.assertEqual(frame.cget("style"), "Dashboard.TFrame")
                    cards = frame.winfo_children()
                    self.assertEqual(len(cards), 2)
                    self.assertTrue(all(card.cget("style") == "DashboardCard.TFrame" for card in cards))
                    self.assertEqual(ttk.Style(self.root).lookup("DashboardCard.TFrame", "background"),
                                     DARK_SURFACE if dark else "#ffffff")
                    widgets = [frame]
                    for widget in widgets:
                        widgets.extend(widget.winfo_children())
                    self.assertFalse(any(
                        isinstance(widget, ttk.Label)
                        and str(app.dashboard.brand_image) in widget.tk.splitlist(widget.cget("image"))
                        for widget in widgets
                    ))
                    labels = [widget for widget in widgets if isinstance(widget, ttk.Label)]
                    self.assertTrue(any("do not connect another person's monitor" in label.cget("text")
                                        for label in labels))
                    for widget in (*cards, *labels, *controls):
                        self.assertTrue(widget.winfo_ismapped(), str(widget))
                        self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth(), str(widget))
                        self.assertGreaterEqual(widget.winfo_height(), widget.winfo_reqheight(), str(widget))
                        self.assertGreaterEqual(widget.winfo_rootx(), frame.winfo_rootx())
                        self.assertGreaterEqual(widget.winfo_rooty(), frame.winfo_rooty())
                        self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(),
                                             frame.winfo_rootx() + frame.winfo_width())
                        self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                             frame.winfo_rooty() + frame.winfo_height())
                    self.assertLessEqual(cards[0].winfo_rooty() + cards[0].winfo_height(), cards[1].winfo_rooty())
                    leaves = [*labels, *controls]
                    for index, first in enumerate(leaves):
                        for second in leaves[index + 1:]:
                            self.assertTrue(
                                first.winfo_rootx() + first.winfo_width() <= second.winfo_rootx()
                                or second.winfo_rootx() + second.winfo_width() <= first.winfo_rootx()
                                or first.winfo_rooty() + first.winfo_height() <= second.winfo_rooty()
                                or second.winfo_rooty() + second.winfo_height() <= first.winfo_rooty(),
                                (str(first), str(second)),
                            )

    def test_dark_mode_styles_widgets_and_popups_without_changing_chart_palette(self):
        self.root.update()
        light_theme = ttk.Style(self.root).theme_use()
        original_text_bg = self.app.note_entry.cget("background")
        self.app.settings.dark_mode_button.invoke()
        self.root.update()
        self.assertTrue(self.app.appearance.dark)
        self.assertEqual(ttk.Style(self.root).theme_use(), DARK_THEME)
        self.assertEqual(self.app.note_entry.cget("background"), DARK_SURFACE)
        self.assertEqual(self.app.note_entry.cget("foreground"), DARK_TEXT)
        self.assertEqual(self.app.dashboard.chart.cget("background"), "white")
        self.assertTrue(load_dark_mode(self.path / "appearance.json"))
        self.app.open_manual_entry()
        dialog = self.app.manual_entry_dialog
        self.root.update()
        self.assertEqual(dialog.canvas.cget("background"), DARK_BACKGROUND)
        self.assertEqual(ttk.Style(self.root).lookup("TLabel", "foreground"), DARK_TEXT)
        dialog.close()
        self.app.dashboard.accessibility.set("Dyslexia")
        self.app.dashboard.accessibility.event_generate("<<ComboboxSelected>>")
        self.assertEqual(self.app.dashboard.chart.cget("background").lower(), "#faf8f5")
        self.app.settings.dark_mode_button.invoke()
        self.root.update()
        self.assertFalse(self.app.appearance.dark)
        self.assertEqual(ttk.Style(self.root).theme_use(), light_theme)
        self.assertEqual(self.app.note_entry.cget("background"), original_text_bg)
        self.assertEqual(self.app.dashboard.chart.cget("background").lower(), "#faf8f5")
        self.assertFalse(load_dark_mode(self.path / "appearance.json"))

    def assert_centered_on_app(self, window):
        for origin, size in (("winfo_rootx", "winfo_width"), ("winfo_rooty", "winfo_height")):
            window_center = getattr(window, origin)() + getattr(window, size)() / 2
            app_center = getattr(self.root, origin)() + getattr(self.root, size)() / 2
            self.assertLessEqual(abs(window_center - app_center), 15, str(window))

    def test_application_dialogs_center_and_follow_both_themes(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.geometry("1100x800+180+100")
        self.root.update()
        factories = (
            ("sync", lambda: (self.app.open_sync(), self.app.sync_dialog)[1]),
            ("sync error", lambda: (
                self.app.show_sync_error("Example", ValueError("Example"), "reading"), self.app.sync_error_dialog,
            )[1]),
            ("sync log", lambda: (self.app.show_sync_log(), self.app.sync_log_dialog)[1]),
            ("manual entry", lambda: (self.app.open_manual_entry(), self.app.manual_entry_dialog)[1]),
            ("CSV import", lambda: (self.app.open_csv_import(), self.app.csv_import_dialog)[1]),
            ("report", lambda: (self.app.open_report(), self.app.report_dialog)[1]),
            ("assessment", lambda: (self.app.open_assessment(), self.app.assessment_dialog)[1]),
            ("monitoring", lambda: (
                self.app.open_monitoring_protocol(), self.app.monitoring_protocol_dialog,
            )[1]),
            ("medication", lambda: MedicationDialog(self.app.medication_register)),
            ("event", lambda: EventDialog(self.app.medication_register)),
        )
        for dark in (False, True):
            if self.app.appearance.dark != dark:
                self.app.settings.dark_mode_button.invoke()
            for name, create in factories:
                with self.subTest(dark=dark, dialog=name):
                    dialog = create()
                    try:
                        self.root.update()
                        self.assert_centered_on_app(dialog)
                        self.assertEqual(dialog.cget("background"), DARK_BACKGROUND if dark else "#f3f6fa")
                        widgets = [dialog]
                        for widget in widgets:
                            widgets.extend(widget.winfo_children())
                        frames = [widget for widget in widgets if isinstance(widget, ttk.Frame)]
                        labels = [widget for widget in widgets if isinstance(widget, ttk.Label)]
                        buttons = [widget for widget in widgets if isinstance(widget, ttk.Button)]
                        self.assertTrue(frames)
                        self.assertTrue(labels)
                        self.assertTrue(all(str(widget.cget("style")).startswith(("Popup.", "PopupCard."))
                                            for widget in frames + labels))
                        self.assertTrue(all(widget.cget("style") == "Popup.TButton" for widget in buttons))
                        for widget in widgets:
                            if isinstance(widget, ttk.Treeview):
                                self.assertEqual(widget.cget("style"), "Popup.Treeview")
                    finally:
                        dialog.close()
                        self.root.update()

    def assert_calendar_at_button(self, window, button):
        border = max(0, window.winfo_rootx() - window.winfo_x())
        title_height = max(0, window.winfo_rooty() - window.winfo_y())
        width = window.winfo_width() + 2 * border
        height = window.winfo_height() + title_height + border
        left, top = button.winfo_vrootx(), button.winfo_vrooty()
        right, bottom = left + button.winfo_vrootwidth(), top + button.winfo_vrootheight()
        expected_x = max(left, min(button.winfo_rootx() - 12, right - width))
        expected_y = button.winfo_rooty() + button.winfo_height()
        if expected_y + height > bottom:
            expected_y = max(top, button.winfo_rooty() - height)
        self.assertAlmostEqual(window.winfo_x(), expected_x, delta=2)
        self.assertAlmostEqual(window.winfo_y(), expected_y, delta=2)

    def test_calendar_follows_button_and_styles_new_month(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.geometry("1100x800+250+120")
        self.root.update()
        self.app.open_manual_entry()
        parent = self.app.manual_entry_dialog
        parent.geometry("+0+0")
        self.root.update()
        self.app.dashboard.period.set("Custom")
        self.app.dashboard.period.event_generate("<<ComboboxSelected>>")
        self.root.update()
        for dark in (False, True):
            if self.app.appearance.dark != dark:
                self.app.settings.dark_mode_button.invoke()
            for owner, anchor in ((self.root, self.app.dashboard.date_controls[1]),
                                  (parent, parent.rows[0].widgets[1])):
                with self.subTest(dark=dark, owner=str(owner)):
                    picker = DatePicker(owner, date(2026, 12, 1), lambda _value: None, anchor)
                    self.root.update()
                    self.assert_calendar_at_button(picker.window, anchor)
                    self.assertEqual(picker.window.cget("background"), DARK_BACKGROUND if dark else "#f3f6fa")
                    picker.shift_month(1)
                    self.root.update()
                    labels = [widget for widget in picker.days.winfo_children() if isinstance(widget, ttk.Label)]
                    self.assertTrue(labels)
                    self.assertTrue(all(widget.cget("style") == "Popup.TLabel" for widget in labels))
                    picker.window.destroy()
        parent.close()

    def test_all_calendar_buttons_anchor_their_own_picker(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.geometry("1100x800+180+40")
        self.root.update()

        def verify(owner, button, variable):
            variable.set("15/06/2026")
            self.root.update()
            existing = set(owner.winfo_children())
            button.invoke()
            self.root.update()
            windows = [child for child in owner.winfo_children()
                       if child not in existing and isinstance(child, tk.Toplevel)]
            self.assertEqual(len(windows), 1, str(button))
            window = windows[0]
            self.assert_calendar_at_button(window, button)
            widgets = [window]
            for widget in widgets:
                widgets.extend(widget.winfo_children())
            day = next(widget for widget in widgets
                       if isinstance(widget, ttk.Button) and widget.cget("text") == "18")
            day.invoke()
            self.root.update()
            self.assertEqual(variable.get(), "18/06/2026")

        dashboard = self.app.dashboard
        dashboard.period.set("Custom")
        dashboard.period.event_generate("<<ComboboxSelected>>")
        for button, variable in zip(dashboard.date_controls[1::2], (dashboard.from_date, dashboard.to_date)):
            verify(self.root, button, variable)

        self.app.tabs.select(self.app.history_tab)
        self.app.range_dropdown.set("Custom")
        self.app.range_dropdown.event_generate("<<ComboboxSelected>>")
        for button, variable in ((self.app.from_calendar_button, self.app.from_date),
                                 (self.app.to_calendar_button, self.app.to_date)):
            verify(self.root, button, variable)

        sessions = self.app.measurement_sessions
        self.app.tabs.select(sessions)
        self.root.update()
        verify(self.root, sessions.calendar_button, sessions.session_date)

        self.app.open_manual_entry()
        manual = self.app.manual_entry_dialog
        manual.add_row()
        for row in manual.rows:
            verify(manual, row.widgets[1], row.values[0])
        with patch("bp_app.manual_entry_view.messagebox.askyesno", return_value=True):
            manual.close()

        self.app.open_report()
        report = self.app.report_dialog
        report.period.set("Custom")
        for button, variable in zip(report.date_controls[1::2], (report.start, report.end)):
            verify(report, button, variable)
        report.close()

        self.app.open_assessment()
        assessment = self.app.assessment_dialog
        widgets = [assessment]
        for widget in widgets:
            widgets.extend(widget.winfo_children())
        buttons = {widget.cget("text"): widget for widget in widgets if isinstance(widget, ttk.Button)}
        for label, variable in (("Choose Monitoring start (day 1) date", assessment.start),
                                ("Choose Monitoring end date", assessment.end)):
            verify(assessment, buttons[label], variable)
        assessment.close()

    def test_calendar_flips_above_button_near_screen_edge(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.update()
        screen_width, screen_height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        parent = tk.Toplevel(self.root)
        parent.geometry(f"200x100+{screen_width - 240}+{screen_height - 145}")
        button = ttk.Button(parent, text="Calendar")
        button.place(x=110, y=55)
        self.root.update()
        picker = DatePicker(parent, date(2026, 12, 1), lambda _value: None, button)
        self.root.update()
        self.assert_calendar_at_button(picker.window, button)
        self.assertLess(picker.window.winfo_y(), button.winfo_rooty())
        picker.window.destroy()
        parent.destroy()

    def test_open_popup_follows_theme_changes(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.update()
        self.app.open_report()
        dialog = self.app.report_dialog
        self.root.update()
        style = ttk.Style(self.root)
        self.assertEqual(style.lookup("Popup.TLabel", "background"), "#f3f6fa")
        self.app.settings.dark_mode_button.invoke()
        self.root.update()
        self.assertEqual(dialog.cget("background"), DARK_BACKGROUND)
        self.assertEqual(style.lookup("Popup.TLabel", "background"), DARK_BACKGROUND)
        self.assertEqual(style.lookup("Popup.TLabel", "foreground"), DARK_TEXT)
        self.app.settings.dark_mode_button.invoke()
        self.root.update()
        self.assertEqual(dialog.cget("background"), "#f3f6fa")
        self.assertEqual(style.lookup("Popup.TLabel", "background"), "#f3f6fa")
        dialog.close()

    def test_popup_styles_preserve_widget_geometry(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.geometry("1100x800+180+100")
        self.root.update()
        factories = (
            lambda: (self.app.open_manual_entry(), self.app.manual_entry_dialog)[1],
            lambda: (self.app.open_csv_import(), self.app.csv_import_dialog)[1],
            lambda: (self.app.open_report(), self.app.report_dialog)[1],
            lambda: (self.app.open_assessment(), self.app.assessment_dialog)[1],
            lambda: (self.app.open_monitoring_protocol(), self.app.monitoring_protocol_dialog)[1],
            lambda: MedicationDialog(self.app.medication_register),
        )
        for dark in (False, True):
            if self.app.appearance.dark != dark:
                self.app.settings.dark_mode_button.invoke()
            for create in factories:
                with patch.object(self.app.appearance, "apply_popup_widget"):
                    dialog = create()
                    self.root.update()
                try:
                    widgets = [dialog]
                    for widget in widgets:
                        widgets.extend(widget.winfo_children())
                    mapped = [widget for widget in widgets if widget.winfo_ismapped()]
                    def geometry(widget):
                        return (widget.winfo_x(), widget.winfo_y(), widget.winfo_width(), widget.winfo_height(),
                                widget.winfo_manager())
                    before = {widget: geometry(widget) for widget in mapped}
                    self.app.appearance.apply_popup_tree(dialog)
                    self.root.update()
                    for widget in mapped:
                        self.assertEqual(geometry(widget), before[widget], (dark, str(dialog), str(widget)))
                finally:
                    dialog.close()
                    self.root.update()

    def test_help_window_remains_exempt_from_popup_centering(self):
        with patch("bp_app.help_view.HelpView.open"):
            self.app.open_help()
        self.root.update()
        help_window = self.app.help_window
        self.assertFalse(getattr(help_window, "_themed_popup", False))
        self.assertGreater(help_window.winfo_width(), 0)
        self.assertGreater(help_window.winfo_height(), 0)
        help_window.destroy()

    def test_system_folder_dialog_is_owned_by_app(self):
        with patch("bp_app.display.filedialog.askdirectory", return_value="") as chooser:
            self.app.choose_folder()
        self.assertIs(chooser.call_args.kwargs["parent"], self.root)

    def test_saved_preference_is_loaded_when_application_reopens(self):
        self.app.settings.dark_mode_button.invoke()
        other_root = tk.Tk()
        other_root.withdraw()
        self.addCleanup(other_root.destroy)
        other = ReadingDisplay(other_root, self.path, self.path, self.database)
        other_root.update()
        self.assertTrue(other.settings.dark_mode.get())
        self.assertEqual(ttk.Style(other_root).theme_use(), DARK_THEME)
        self.assertEqual(other.note_entry.cget("background"), DARK_SURFACE)
        self.assert_navigation_icons(other, True)

    def test_existing_and_new_dropdowns_follow_appearance_switches(self):
        combo = self.app.dashboard.accessibility
        popup = self.root.tk.call("ttk::combobox::PopdownWindow", str(combo))
        listbox = str(popup) + ".f.l"
        original = self.root.tk.call(listbox, "cget", "-background")
        self.app.settings.dark_mode_button.invoke()
        self.assertEqual(self.root.tk.call(listbox, "cget", "-background"), DARK_SURFACE)
        new_combo = self.app.dashboard.period
        new_popup = self.root.tk.call("ttk::combobox::PopdownWindow", str(new_combo))
        new_listbox = str(new_popup) + ".f.l"
        self.assertEqual(self.root.tk.call(new_listbox, "cget", "-background"), DARK_SURFACE)
        self.assertEqual(self.root.tk.call(new_listbox, "cget", "-selectbackground"), DARK_SELECT)
        self.app.settings.dark_mode_button.invoke()
        self.assertEqual(self.root.tk.call(listbox, "cget", "-background"), original)
        self.assertEqual(self.root.tk.call(new_listbox, "cget", "-background"), original)

    def test_write_failure_restores_previous_appearance(self):
        original = ttk.Style(self.root).theme_use()
        with patch("bp_app.display.save_dark_mode", side_effect=OSError("cannot write")), \
                patch("bp_app.display.messagebox.showerror") as error:
            self.app.settings.dark_mode_button.invoke()
        error.assert_called_once()
        self.assertFalse(self.app.settings.dark_mode.get())
        self.assertFalse(self.app.appearance.dark)
        self.assertEqual(ttk.Style(self.root).theme_use(), original)
        self.assert_navigation_icons(self.app, False)
        self.assertFalse((self.path / "appearance.json").exists())
        self.app.settings.dark_mode_button.invoke()
        with patch("bp_app.display.save_dark_mode", side_effect=OSError("cannot write")), \
                patch("bp_app.display.messagebox.showerror") as error:
            self.app.settings.dark_mode_button.invoke()
        error.assert_called_once()
        self.assertTrue(self.app.settings.dark_mode.get())
        self.assertTrue(self.app.appearance.dark)
        self.assert_navigation_icons(self.app, True)
        self.assertTrue(load_dark_mode(self.path / "appearance.json"))

    def test_toggle_preserves_unsaved_fields(self):
        self.app.tabs.select(self.app.settings)
        self.root.update()
        self.app.settings.values[0].set("123")
        self.assertTrue(self.app.settings.is_dirty())
        self.app.settings.dark_mode_button.invoke()
        self.assertEqual(self.app.settings.values[0].get(), "123")
        self.assertTrue(self.app.settings.is_dirty())

    def test_invalid_preference_is_reported_without_overwriting(self):
        preference = self.path / "appearance.json"
        preference.write_text('{"dark_mode": "yes"}', encoding="utf-8")
        other_root = tk.Tk()
        other_root.withdraw()
        self.addCleanup(other_root.destroy)
        with patch("bp_app.display.messagebox.showerror") as error:
            other = ReadingDisplay(other_root, self.path, self.path, self.database)
        error.assert_called_once()
        self.assertFalse(other.appearance.dark)
        self.assertEqual(json.loads(preference.read_text(encoding="utf-8")), {"dark_mode": "yes"})

    def test_preference_and_colors(self):
        path = self.path / "appearance.json"
        self.assertFalse(load_dark_mode(path))
        save_dark_mode(path, True)
        self.assertTrue(load_dark_mode(path))
        self.assertGreaterEqual(contrast(DARK_TEXT, DARK_BACKGROUND), 4.5)
        self.assertGreaterEqual(contrast(DARK_TEXT, DARK_SURFACE), 4.5)
        self.assertGreaterEqual(contrast(DARK_DISABLED, DARK_BACKGROUND), 4.5)


if __name__ == "__main__":
    unittest.main()
