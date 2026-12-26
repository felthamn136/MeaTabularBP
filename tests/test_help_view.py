import gc
import hashlib
import json
import tempfile
import tkinter as tk
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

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
        self.assertIn("assignments are manual are out of date", help_view.update_notice.cget("text"))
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


if __name__ == "__main__":
    unittest.main()
