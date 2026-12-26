import gc
import hashlib
import io
import json
import tempfile
import tkinter as tk
import unittest
import zipfile
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

from PIL import Image, ImageTk

from bp_app.display import ReadingDisplay
from bp_app.help_view import GUIDE_PATH, HelpView


class HelpViewTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name)
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_window_navigation_search_and_enlargement(self):
        app = ReadingDisplay(self.root, self.path, self.path, self.path / "readings.sqlite3")
        self.root.update()
        self.assertFalse(any(app.tabs.tab(tab, "text") == "Help" for tab in app.tabs.tabs()))
        app.help_button.invoke()
        self.root.update()
        help_view = app.help_window.view
        self.assertIsNone(self.root.grab_current())
        self.assertEqual(help_view.page_status.get(), "Page 1 of 23")
        self.assertEqual(len(help_view.manifest["sections"]), 15)
        normal_width = help_view.display_image.width()
        help_view.large.set(True)
        help_view.show_image()
        self.assertGreater(help_view.display_image.width(), normal_width)
        help_view.next_button.invoke()
        self.assertEqual(help_view.page_number, 2)
        help_view.previous_button.invoke()
        self.assertEqual(help_view.page_number, 1)
        help_view.section.current(6)
        help_view.open_section()
        self.assertEqual(help_view.page_number, help_view.manifest["sections"][6]["page"])
        help_view.search_text.set("  pInK   NoIsE  ")
        help_view.search()
        first = help_view.page_number
        self.assertIn("pink noise", " ".join(help_view.manifest["pages"][first - 1].casefold().split()))
        help_view.search()
        self.assertNotEqual(first, help_view.page_number)
        help_view.search_text.set("Statistics snapshot")
        help_view.search()
        self.assertEqual(help_view.page_number, 20)
        last_page = help_view.page_number
        help_view.search_text.set("not-a-real-guide-phrase-78463")
        help_view.search()
        self.assertIn("No matching page", help_view.status.get())
        self.assertEqual(help_view.page_number, last_page)
        app.settings.dark_mode_button.invoke()
        self.assertIsNotNone(help_view.display_image)

    def test_help_remains_open_while_using_app_and_reuses_window(self):
        app = ReadingDisplay(self.root, self.path, self.path, self.path / "readings.sqlite3")
        app.tabs.select(app.settings)
        self.root.update()
        app.settings.values[0].set("123")
        with patch("bp_app.settings.messagebox.askyesnocancel") as prompt:
            app.help_button.invoke()
            self.root.update()
            window = app.help_window
            window.view.next_button.invoke()
            app.settings.values[1].set("140")
            app.help_button.invoke()
            self.root.update()
        prompt.assert_not_called()
        self.assertIs(app.help_window, window)
        self.assertEqual(window.view.page_number, 2)
        self.assertEqual(app.tabs.select(), str(app.settings))
        self.assertEqual(app.settings.values[0].get(), "123")
        self.assertEqual(app.settings.values[1].get(), "140")
        window.destroy()
        app.help_button.invoke()
        self.assertIsNot(app.help_window, window)
        self.assertEqual(app.help_window.view.page_number, 1)

    def test_initial_window_fits_page_without_scrollbars(self):
        app = ReadingDisplay(self.root, self.path, self.path, self.path / "readings.sqlite3")
        app.help_button.invoke()
        window = app.help_window
        self.root.update()
        view = window.view
        canvas = view.canvas
        page_width, page_height = view.page_image.size
        expected_width = max(
            view.winfo_reqwidth(),
            round(canvas.winfo_height() * page_width / page_height) + window.winfo_width() - canvas.winfo_width(),
        )
        expected_width = min(expected_width, max(320, window.winfo_screenwidth() - 60))
        self.assertAlmostEqual(window.winfo_width(), expected_width, delta=2)
        widgets = [view]
        for widget in widgets:
            widgets.extend(widget.winfo_children())
        self.assertFalse(any(isinstance(widget, ttk.Scrollbar) for widget in widgets))
        self.assertLessEqual(view.display_image.width(), canvas.winfo_width())
        self.assertLessEqual(view.display_image.height(), canvas.winfo_height())
        window.geometry("900x500")
        window.update()
        self.assertEqual((window.winfo_width(), window.winfo_height()), (900, 500))

    def test_enlarged_page_remains_scrollable_without_scrollbars(self):
        window = tk.Toplevel(self.root)
        window.geometry("500x700")
        view = HelpView(window)
        view.pack(fill="both", expand=True)
        view.open()
        window.update()
        view.large.set(True)
        view.show_image()
        canvas = view.canvas
        self.assertGreater(view.display_image.width(), canvas.winfo_width())
        self.assertGreater(view.display_image.height(), canvas.winfo_height())
        canvas.event_generate("<MouseWheel>", delta=-120, x=10, y=10)
        self.assertGreater(canvas.yview()[0], 0)
        canvas.event_generate("<Shift-MouseWheel>", delta=-120, x=10, y=10)
        self.assertGreater(canvas.xview()[0], 0)
        canvas.xview_moveto(0)
        canvas.yview_moveto(0)
        self.assertEqual(view.scroll_by(True, 1), "break")
        self.assertEqual(view.scroll_by(False, 1, "pages"), "break")
        self.assertGreater(canvas.xview()[0], 0)
        self.assertGreater(canvas.yview()[0], 0)

    def test_icon_toolbar_remains_usable_in_a_narrow_window(self):
        window = tk.Toplevel(self.root)
        window.geometry("320x620")
        view = HelpView(window)
        view.pack(fill="both", expand=True)
        view.open()
        window.update()
        buttons = (
            (view.previous_button, "Previous page"),
            (view.next_button, "Next page"),
            (view.search_button, "Find next page"),
            (view.reload_button, "Reload guide"),
        )
        for button, label in buttons:
            with self.subTest(label=label):
                self.assertEqual(button.cget("text"), label)
                self.assertEqual(str(button.cget("compound")), "image")
                self.assertTrue(button.cget("image"))
                left = button.winfo_rootx() - view.winfo_rootx()
                self.assertGreaterEqual(left, 0)
                self.assertLessEqual(left + button.winfo_width(), view.winfo_width())
                button.event_generate("<Enter>")
                window.update()
                self.assertEqual(view.icon_hint.get(), label)
                button.event_generate("<Leave>")
        for control in (view.section, view.search_entry, view.zoom_button):
            left = control.winfo_rootx() - view.winfo_rootx()
            self.assertGreaterEqual(left, 0)
            self.assertLessEqual(left + control.winfo_width(), view.winfo_width())
        self.assertGreater(view.canvas.winfo_height(), 100)
        view.next_button.event_generate("<FocusIn>")
        self.assertEqual(view.icon_hint.get(), "Next page")
        view.next_button.event_generate("<FocusOut>")
        self.assertEqual(view.icon_hint.get(), "")
        self.assertTrue(view.previous_button.instate(["disabled"]))
        view.next_button.invoke()
        self.assertEqual(view.page_number, 2)
        view.previous_button.invoke()
        self.assertEqual(view.page_number, 1)
        view.search_text.set("Statistics snapshot")
        view.search_button.invoke()
        self.assertEqual(view.page_number, 20)
        view.reload_button.invoke()
        self.assertEqual(view.page_number, 1)

    def test_icon_colors_follow_appearance_changes(self):
        app = ReadingDisplay(self.root, self.path, self.path, self.path / "readings.sqlite3")
        app.help_button.invoke()
        self.root.update()
        view = app.help_window.view
        light = ImageTk.getimage(view.icons["previous"][0]).getpixel((6, 10))
        app.settings.dark_mode_button.invoke()
        self.root.update()
        dark = ImageTk.getimage(view.icons["previous"][0]).getpixel((6, 10))
        self.assertNotEqual(light, dark)
        self.assertEqual(view.previous_button.cget("text"), "Previous page")
        app.settings.dark_mode_button.invoke()
        self.root.update()
        restored = ImageTk.getimage(view.icons["previous"][0]).getpixel((6, 10))
        self.assertEqual(light, restored)

    def test_closing_help_cancels_pending_layout_work(self):
        window = tk.Toplevel(self.root)
        view = HelpView(window)
        view.pack(fill="both", expand=True)
        view.open()
        window.update()
        view.schedule_icons()
        view.schedule_status_wrap()
        view.schedule_resize(None)
        jobs = (view.icon_job, view.status_job, view.resize_job)
        self.assertTrue(all(jobs))
        view.destroy()
        remaining = self.root.tk.splitlist(self.root.tk.call("after", "info"))
        self.assertTrue(all(job not in remaining for job in jobs))

    def test_pages_fit_and_resize_with_the_help_window(self):
        window = tk.Toplevel(self.root)
        window.geometry("900x500")
        view = HelpView(window)
        view.pack(fill="both", expand=True)
        view.open()
        window.update()
        with zipfile.ZipFile(GUIDE_PATH) as archive:
            with Image.open(io.BytesIO(archive.read("pages/001.png"))) as page:
                page_width, page_height = page.size

        def assert_fits():
            width, height = view.canvas.winfo_width(), view.canvas.winfo_height()
            scale = min(width / page_width, height / page_height)
            self.assertEqual(
                (view.display_image.width(), view.display_image.height()),
                (max(1, round(page_width * scale)), max(1, round(page_height * scale))),
            )
            self.assertEqual(
                view.canvas.coords(view.canvas.find_all()[0]),
                [float((width - view.display_image.width()) // 2),
                 float((height - view.display_image.height()) // 2)],
            )
            return view.display_image.width(), view.display_image.height()

        short = assert_fits()
        window.geometry("700x800")
        window.update()
        tall = assert_fits()
        self.assertGreater(tall[0], short[0])
        self.assertGreater(tall[1], short[1])
        view.large.set(True)
        view.show_image()
        self.assertGreater(view.display_image.height(), view.canvas.winfo_height())
        view.canvas.yview_moveto(0.25)
        window.geometry("850x650")
        window.update()
        self.assertTrue(view.large.get())
        self.assertGreater(view.display_image.height(), view.canvas.winfo_height())
        self.assertAlmostEqual(view.canvas.yview()[0], 0.25, delta=0.01)
        view.large.set(False)
        view.show_image()
        assert_fits()
        view.next()
        window.update()
        self.assertEqual(view.page_number, 2)
        self.assertLessEqual(view.display_image.width(), view.canvas.winfo_width())
        self.assertLessEqual(view.display_image.height(), view.canvas.winfo_height())

    def test_invalid_page_keeps_the_current_page_visible(self):
        archive_path = self.path / "invalid-page.zip"
        with zipfile.ZipFile(GUIDE_PATH) as bundled:
            first_image = bundled.read("pages/001.png")
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps({
                "version": 1,
                "sections": [{"title": "Section", "page": 1}],
                "pages": ["first page", "second page"],
            }))
            archive.writestr("pages/001.png", first_image)
            archive.writestr("pages/002.png", b"not a PNG")
        window = tk.Toplevel(self.root)
        view = HelpView(window, archive_path)
        view.pack(fill="both", expand=True)
        view.open()
        window.update()
        previous = view.display_image
        self.assertFalse(view.show_page(2))
        self.assertEqual(view.page_number, 1)
        self.assertIs(view.display_image, previous)
        self.assertIn("Could not open guide page 2", view.status.get())

    def test_render_error_keeps_the_current_page_visible(self):
        window = tk.Toplevel(self.root)
        view = HelpView(window)
        view.pack(fill="both", expand=True)
        view.open()
        window.update()
        previous_image, previous_page = view.display_image, view.page_image
        with patch("bp_app.help_view.ImageTk.PhotoImage", side_effect=tk.TclError("display error")):
            self.assertFalse(view.show_page(2))
        self.assertEqual(view.page_number, 1)
        self.assertIs(view.page_image, previous_page)
        self.assertIs(view.display_image, previous_image)
        self.assertIn("Could not display guide page 2", view.status.get())

    def test_missing_guide_reports_error_and_can_reload(self):
        missing = self.path / "guide.zip"
        help_view = HelpView(self.root, missing)
        help_view.open()
        self.assertIn("Could not load the user guide", help_view.status.get())
        self.assertTrue(help_view.search_button.instate(["disabled"]))
        missing.write_bytes(GUIDE_PATH.read_bytes())
        help_view.load()
        self.assertEqual(help_view.page_number, 1)
        self.assertTrue(help_view.search_button.instate(["!disabled"]))

    def test_missing_page_does_not_report_successful_search(self):
        archive_path = self.path / "incomplete.zip"
        with zipfile.ZipFile(GUIDE_PATH) as bundled:
            first_image = bundled.read("pages/001.png")
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps({
                "version": 1,
                "sections": [{"title": "Section", "page": 1}],
                "pages": ["first page", "needle"],
            }))
            archive.writestr("pages/001.png", first_image)
        help_view = HelpView(self.root, archive_path)
        help_view.open()
        help_view.search_text.set("needle")
        help_view.search()
        self.assertEqual(help_view.page_number, 1)
        self.assertIn("Could not open guide page 2", help_view.status.get())

    def test_packaged_guide_has_source_and_every_indexed_page(self):
        with zipfile.ZipFile(GUIDE_PATH) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(hashlib.sha256(archive.read("guide.pdf")).hexdigest(), manifest["pdf_sha256"])
            for number in range(1, len(manifest["pages"]) + 1):
                self.assertTrue(archive.read(f"pages/{number:03d}.png").startswith(b"\x89PNG\r\n\x1a\n"))

    def test_packaged_guide_describes_current_features(self):
        with zipfile.ZipFile(GUIDE_PATH) as archive:
            pages = json.loads(archive.read("manifest.json"))["pages"]
        for number in (11, 14, 22):
            self.assertIn("device setup", pages[number - 1].casefold())
        self.assertNotIn("device settings", " ".join(pages).casefold())
        self.assertIn("question-mark help button", " ".join(pages[10].casefold().split()))
        self.assertIn("about: view the application version", " ".join(pages[10].casefold().split()))
        self.assertIn(r"%userprofile%\meatabula-beta\sqlite_userdate\readings.sqlite3",
                      " ".join(pages[20].casefold().split()))
        self.assertIn("reinstalling or upgrading the beta preserves",
                      " ".join(pages[20].casefold().split()))
        version = (Path(__file__).resolve().parent.parent / "bp_app" / "assets" /
                   "app_version.txt").read_text(encoding="ascii").strip()
        self.assertIn(f"Version {version}", pages[0])
        self.assertNotRegex(" ".join(pages).casefold(), r"\bpoc[\s_-]*\d+")
        for page in pages:
            footers = [line for line in page.splitlines() if "MEA TABULA" in line and "PORTABLE BETA EDITION" in line]
            self.assertTrue(footers)
            self.assertTrue(all("WORKING DRAFT" not in footer for footer in footers))
        faq = " ".join(pages[22].casefold().split())
        self.assertIn("major.minor.patch", faq)
        self.assertIn("about tab shows the installed version", faq)
        self.assertIn("database schema versions are separate", faq)
        dashboard, sessions, statistics, report = (
            " ".join(pages[number - 1].casefold().split()) for number in (12, 17, 18, 20)
        )
        self.assertIn("last seven calendar days", dashboard)
        self.assertIn("one combined blood pressure and pulse chart", dashboard)
        self.assertIn("does not offer an all readings preset", dashboard)
        self.assertNotIn("smoothed trend line", dashboard)
        self.assertIn("automatically assign new bluetooth readings", sessions)
        self.assertIn("remain unassigned", sessions)
        self.assertIn("outside purple", statistics)
        self.assertIn("135/85", statistics)
        self.assertIn("not diagnoses", statistics)
        self.assertIn("statistics is optional", report)
        self.assertNotIn("last 12 months", report)
        self.assertIn("custom period", report)
        self.assertIn("invalidates the preview", report)
        self.assertIn("one landscape page", report)


if __name__ == "__main__":
    unittest.main()
