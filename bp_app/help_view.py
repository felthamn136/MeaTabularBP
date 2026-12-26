"""Offline, page-preserving viewer for the bundled user guide."""

import json
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import ttk

from .appearance import apply_current_appearance


GUIDE_PATH = Path(__file__).parent / "assets" / "user_guide.zip"


class HelpWindow(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Mea Tabula Help")
        self.geometry("800x600")
        self.view = HelpView(self)
        self.view.pack(fill="both", expand=True)
        apply_current_appearance(self)
        self.view.open()


def load_manifest(path):
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise ValueError("The guide index has an unsupported format.")
    pages = manifest.get("pages")
    sections = manifest.get("sections")
    if (
        not isinstance(pages, list) or not pages
        or any(not isinstance(page, str) for page in pages)
        or not isinstance(sections, list) or not sections
        or any(
            not isinstance(section, dict)
            or not isinstance(section.get("title"), str)
            or type(section.get("page")) is not int
            or not 1 <= section["page"] <= len(pages)
            for section in sections
        )
    ):
        raise ValueError("The guide index is incomplete or invalid.")
    return manifest


class HelpView(ttk.Frame):
    def __init__(self, parent, guide_path=GUIDE_PATH):
        super().__init__(parent, padding=8)
        self.guide_path = guide_path
        self.manifest = None
        self.page_number = 0
        self.page_image = None
        self.display_image = None
        self.last_search = ""
        self.status = tk.StringVar(master=self, value="Open Help to load the user guide.")
        self.page_status = tk.StringVar(master=self)
        self.search_text = tk.StringVar(master=self)
        self.large = tk.BooleanVar(master=self, value=False)

        self.update_notice = ttk.Label(
            self, wraplength=740, justify="left",
            text="Guide update: Bluetooth session assignment can now be enabled in Settings. "
                 "Automatic sessions use wake-based tracking days in assessments; other readings use calendar dates. "
                 "The guide's statements that all session assignments are manual are out of date. "
                 "GP reports now also include daily-average charts. The Dashboard now combines blood pressure "
                 "and pulse and defaults to seven-day daily averages; clear Daily averages for individual readings. "
                 "The Dashboard no longer has line-style options.",
        )
        self.update_notice.pack(anchor="w", pady=(0, 6))
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(0, 6))
        ttk.Label(header, text="Section:").pack(side="left", padx=(0, 5))
        self.section = ttk.Combobox(header, state="disabled", width=52)
        self.section.pack(side="left", padx=(0, 8))
        self.section.bind("<<ComboboxSelected>>", self.open_section)
        self.previous_button = ttk.Button(header, text="Previous page", command=self.previous, state="disabled")
        self.previous_button.pack(side="left", padx=(0, 5))
        self.next_button = ttk.Button(header, text="Next page", command=self.next, state="disabled")
        self.next_button.pack(side="left", padx=(0, 8))
        ttk.Label(header, textvariable=self.page_status).pack(side="left")

        tools = ttk.Frame(self)
        tools.pack(fill="x", pady=(0, 6))
        ttk.Label(tools, text="Find in guide:").pack(side="left", padx=(0, 5))
        self.search_entry = ttk.Entry(tools, textvariable=self.search_text, width=28)
        self.search_entry.pack(side="left", padx=(0, 5))
        self.search_entry.bind("<Return>", self.search)
        self.search_button = ttk.Button(tools, text="Find next page", command=self.search, state="disabled")
        self.search_button.pack(side="left", padx=(0, 12))
        self.zoom_button = ttk.Checkbutton(tools, text="Larger page", variable=self.large, command=self.show_image)
        self.zoom_button.pack(side="left", padx=(0, 12))
        ttk.Button(tools, text="Reload guide", command=self.load).pack(side="left")
        ttk.Label(self, textvariable=self.status, wraplength=1000).pack(anchor="w", pady=(0, 6))

        content = ttk.Frame(self)
        content.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(content, highlightthickness=0, background="#e5e9ec")
        vertical = ttk.Scrollbar(content, orient="vertical", command=self.canvas.yview)
        horizontal = ttk.Scrollbar(content, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        content.rowconfigure(0, weight=1)
        content.columnconfigure(0, weight=1)
        self.canvas.bind("<MouseWheel>", self.scroll)

    def load(self):
        try:
            manifest = load_manifest(self.guide_path)
        except (OSError, zipfile.BadZipFile, KeyError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            self.manifest = None
            self.page_image = None
            self.display_image = None
            self.canvas.delete("all")
            self.page_status.set("")
            self.section.set("")
            self.section.configure(state="disabled")
            self.previous_button.configure(state="disabled")
            self.next_button.configure(state="disabled")
            self.search_button.configure(state="disabled")
            self.status.set(f"Could not load the user guide: {exc}. Check the installation and select Reload guide.")
            return
        self.manifest = manifest
        self.section.configure(values=tuple(item["title"] for item in manifest["sections"]), state="readonly")
        self.search_button.configure(state="normal")
        self.last_search = ""
        self.show_page(1)

    def open(self):
        if self.manifest is None:
            self.load()

    def show_page(self, number):
        if self.manifest is None or not 1 <= number <= len(self.manifest["pages"]):
            return False
        try:
            with zipfile.ZipFile(self.guide_path) as archive:
                data = archive.read(f"pages/{number:03d}.png")
            image = tk.PhotoImage(master=self, data=data, format="png")
        except (OSError, zipfile.BadZipFile, KeyError, tk.TclError) as exc:
            self.status.set(f"Could not open guide page {number}: {exc}. Check the installation and reload the guide.")
            return False
        self.page_image = image
        self.page_number = number
        self.show_image()
        current_section = next(
            (index for index in reversed(range(len(self.manifest["sections"])))
             if self.manifest["sections"][index]["page"] <= number),
            None,
        )
        if current_section is None:
            self.section.set("")
        else:
            self.section.current(current_section)
        self.page_status.set(f"Page {number} of {len(self.manifest['pages'])}")
        self.previous_button.configure(state="normal" if number > 1 else "disabled")
        self.next_button.configure(state="normal" if number < len(self.manifest["pages"]) else "disabled")
        self.status.set("Choose a section, turn pages or search for a word or phrase.")
        return True

    def show_image(self):
        if self.page_image is None:
            return
        self.display_image = self.page_image if self.large.get() else self.page_image.subsample(2, 2)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.display_image, anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, self.display_image.width(), self.display_image.height()))
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def previous(self):
        self.show_page(self.page_number - 1)

    def next(self):
        self.show_page(self.page_number + 1)

    def open_section(self, _event=None):
        index = self.section.current()
        if self.manifest is not None and index >= 0:
            self.show_page(self.manifest["sections"][index]["page"])

    def search(self, _event=None):
        if self.manifest is None:
            return
        query = " ".join(self.search_text.get().casefold().split())
        if not query:
            self.status.set("Enter a word or phrase to search the guide.")
            return
        pages = self.manifest["pages"]
        start = self.page_number if query == self.last_search else max(0, self.page_number - 1)
        self.last_search = query
        for offset in range(len(pages)):
            index = (start + offset) % len(pages)
            if query in " ".join(pages[index].casefold().split()):
                if self.show_page(index + 1):
                    self.status.set(f"Found on page {index + 1}. Select Find next page to continue searching.")
                return
        self.status.set("No matching page found. Try a different word or phrase.")

    def scroll(self, event):
        self.canvas.yview_scroll(-int(event.delta / 120), "units")
