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

    def test_dashboard_graphic_is_smooth_scaled_and_visible_in_both_modes(self):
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
            logo = dashboard.brand_label
            dropdown = dashboard.line_style
            self.assertGreater(logo.winfo_rootx(), dropdown.winfo_rootx() + dropdown.winfo_width())
            self.assertEqual(logo.winfo_rooty() + logo.winfo_height(), dropdown.winfo_rooty() + dropdown.winfo_height())
            self.assertEqual(dropdown.winfo_width(), dropdown.winfo_reqwidth())
            self.assertGreaterEqual(dashboard.chart.winfo_height(), 200)
            self.assertTrue(dashboard.chart.find_withtag("chart-axis"))
        self.app.settings.dark_mode_button.invoke()
        self.root.update()
        style = ttk.Style(self.root)
        self.assertEqual(style.lookup("TLabel", "background"), style.lookup("TFrame", "background"))
        self.assertTrue(dashboard.brand_label.winfo_ismapped())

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

    def test_all_tabs_show_the_same_logo_without_covering_controls(self):
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.update()
        app = self.app
        image = app.dashboard.brand_image
        logos = (
            app.dashboard.brand_label, app.history_brand_label, app.measurement_sessions.brand_label,
            app.statistics.brand_label, app.medication_register.brand_label, app.settings.brand_label,
            app.device_brand_label,
        )

        def rectangle(widget):
            x, y = widget.winfo_rootx(), widget.winfo_rooty()
            return (x, y, x + widget.winfo_width(), y + widget.winfo_height())

        def overlaps(first, second):
            return first[0] < second[2] and first[2] > second[0] and first[1] < second[3] and first[3] > second[1]

        for geometry in ("1280x720", "800x600"):
            self.root.geometry(geometry)
            for tab, logo in zip(app.tabs.tabs(), logos):
                app.tabs.select(tab)
                self.root.update()
                frame = self.root.nametowidget(tab)
                self.assertIs(logo.image, image)
                self.assertTrue(logo.winfo_ismapped())
                self.assertEqual((logo.winfo_width(), logo.winfo_height()),
                                 (app.dashboard.brand_label.winfo_width(), app.dashboard.brand_label.winfo_height()))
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
