import gc
import json
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

from PIL import Image, ImageChops, ImageTk

from bp_app.appearance import (
    DARK_BACKGROUND, DARK_DISABLED, DARK_SELECT, DARK_SURFACE, DARK_TEXT, DARK_THEME, load_dark_mode, save_dark_mode,
)
from bp_app.branding import set_application_icon
from bp_app.dashboard import WrappingFrame
from bp_app.display import ReadingDisplay


def contrast(first, second):
    def luminance(color):
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
        return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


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

    def test_other_tabs_show_the_same_logo_without_covering_controls(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.update()
        app = self.app
        image = app.dashboard.brand_image
        logos = (app.statistics.brand_label, app.medication_register.brand_label,
                 app.settings.brand_label, app.device_brand_label)

        def rectangle(widget):
            x, y = widget.winfo_rootx(), widget.winfo_rooty()
            return (x, y, x + widget.winfo_width(), y + widget.winfo_height())

        def overlaps(first, second):
            return first[0] < second[2] and first[2] > second[0] and first[1] < second[3] and first[3] > second[1]

        for geometry in ("1280x720", "800x600"):
            self.root.geometry(geometry)
            for tab, logo in zip(app.tabs.tabs()[3:], logos):
                app.tabs.select(tab)
                self.root.update()
                frame = self.root.nametowidget(tab)
                self.assertIs(logo.image, image)
                self.assertTrue(logo.winfo_ismapped())
                self.assertGreaterEqual(logo.winfo_width(), image.width())
                self.assertGreaterEqual(logo.winfo_height(), image.height())
                self.assertLessEqual(frame.winfo_rootx() + frame.winfo_width() - rectangle(logo)[2], 16)
                widgets = [frame]
                for widget in widgets:
                    widgets.extend(widget.winfo_children())
                for widget in widgets:
                    if widget is logo or not widget.winfo_ismapped() or widget.winfo_children():
                        continue
                    self.assertFalse(overlaps(rectangle(widget), rectangle(logo)), (geometry, tab, str(widget)))
        app.tabs.select(app.settings)
        self.root.update()
        app.settings.dark_mode_button.invoke()
        self.root.update()
        self.assertTrue(app.settings.brand_label.winfo_ismapped())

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
        self.assertFalse((self.path / "appearance.json").exists())
        self.app.settings.dark_mode_button.invoke()
        with patch("bp_app.display.save_dark_mode", side_effect=OSError("cannot write")), \
                patch("bp_app.display.messagebox.showerror") as error:
            self.app.settings.dark_mode_button.invoke()
        error.assert_called_once()
        self.assertTrue(self.app.settings.dark_mode.get())
        self.assertTrue(self.app.appearance.dark)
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
