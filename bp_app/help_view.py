"""Offline, page-preserving viewer for the bundled user guide."""

import io
import json
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from .appearance import DARK_DISABLED, DARK_TEXT, apply_current_appearance


GUIDE_PATH = Path(__file__).parent / "assets" / "user_guide.zip"


def help_icon(master, name, color):
    scale = 3
    image = Image.new("RGBA", (20 * scale, 20 * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def points(coordinates):
        return tuple(value * scale for value in coordinates)

    if name == "previous":
        draw.line(points((12, 4, 6, 10, 12, 16)), fill=color, width=2 * scale, joint="curve")
    elif name == "next":
        draw.line(points((8, 4, 14, 10, 8, 16)), fill=color, width=2 * scale, joint="curve")
    elif name == "search":
        draw.ellipse(points((3, 3, 13, 13)), outline=color, width=2 * scale)
        draw.line(points((12, 12, 17, 17)), fill=color, width=2 * scale)
    elif name == "reload":
        draw.arc(points((3, 3, 17, 17)), start=45, end=315, fill=color, width=2 * scale)
        draw.line(points((12, 3, 17, 3, 17, 8)), fill=color, width=2 * scale, joint="curve")
    else:
        raise ValueError(f"Unknown Help icon: {name}")
    return ImageTk.PhotoImage(image.resize((20, 20), Image.Resampling.LANCZOS), master=master)


class HelpWindow(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.withdraw()
        self.title("Mea Tabula Help")
        height = min(800, max(320, self.winfo_screenheight() - 100))
        width = min(800, max(320, self.winfo_screenwidth() - 60))
        self.geometry(f"{width}x{height}")
        self.view = HelpView(self)
        self.view.pack(fill="both", expand=True)
        apply_current_appearance(self)
        self.view.open()
        if self.view.page_image is not None:
            self.initial_size_binding = self.view.canvas.bind("<Configure>", self.fit_initial_page, add="+")
        self.deiconify()

    def fit_initial_page(self, event):
        if event.width <= 1 or event.height <= 1:
            return
        self.view.canvas.unbind("<Configure>", self.initial_size_binding)
        if self.view.page_image is None:
            return
        page_width, page_height = self.view.page_image.size
        width = max(
            self.view.winfo_reqwidth(),
            round(event.height * page_width / page_height) + self.winfo_width() - event.width,
        )
        width = min(width, max(320, self.winfo_screenwidth() - 60))
        self.geometry(f"{width}x{self.winfo_height()}")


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
        self.resize_job = None
        self.last_search = ""
        self.status = tk.StringVar(master=self, value="Open Help to load the user guide.")
        self.page_status = tk.StringVar(master=self)
        self.search_text = tk.StringVar(master=self)
        self.large = tk.BooleanVar(master=self, value=False)
        self.icon_hint = tk.StringVar(master=self)
        self.icons = {}
        self.icon_job = None
        self.status_job = None

        header = ttk.Frame(self)
        header.pack(fill="x", pady=(0, 6))
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text="Section:").grid(row=0, column=0, sticky="w", padx=(0, 5))
        self.section = ttk.Combobox(header, state="disabled", width=1)
        self.section.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        self.section.bind("<<ComboboxSelected>>", self.open_section)
        self.previous_button = self.icon_button(header, "Previous page", self.previous, state="disabled")
        self.previous_button.grid(row=0, column=2, padx=(0, 4))
        self.next_button = self.icon_button(header, "Next page", self.next, state="disabled")
        self.next_button.grid(row=0, column=3, padx=(0, 8))
        ttk.Label(header, textvariable=self.page_status, width=13).grid(row=0, column=4, sticky="w")

        tools = ttk.Frame(self)
        tools.pack(fill="x", pady=(0, 6))
        tools.columnconfigure(1, weight=1)
        ttk.Label(tools, text="Find:").grid(row=0, column=0, sticky="w", padx=(0, 5))
        self.search_entry = ttk.Entry(tools, textvariable=self.search_text, width=1)
        self.search_entry.grid(row=0, column=1, sticky="ew", padx=(0, 5))
        self.search_entry.bind("<Return>", self.search)
        self.search_button = self.icon_button(tools, "Find next page", self.search, state="disabled")
        self.search_button.grid(row=0, column=2, padx=(0, 10))
        self.zoom_button = ttk.Checkbutton(tools, text="Larger page", variable=self.large, command=self.show_image)
        self.zoom_button.grid(row=0, column=3, padx=(0, 10))
        self.reload_button = self.icon_button(tools, "Reload guide", self.load)
        self.reload_button.grid(row=0, column=4)
        self.icon_buttons = {
            "previous": self.previous_button, "next": self.next_button,
            "search": self.search_button, "reload": self.reload_button,
        }
        self.refresh_icons()
        self.bind("<<ThemeChanged>>", self.schedule_icons, add="+")

        self.status_row = ttk.Frame(self)
        self.status_row.pack(fill="x", pady=(0, 6))
        self.hint_label = ttk.Label(self.status_row, textvariable=self.icon_hint)
        self.hint_label.pack(side="right", padx=(8, 0))
        self.status_label = ttk.Label(self.status_row, textvariable=self.status, justify="left")
        self.status_label.pack(side="left", fill="x", expand=True)
        self.status_row.bind("<Configure>", self.schedule_status_wrap)
        self.icon_hint.trace_add("write", self.schedule_status_wrap)
        self.bind("<Destroy>", self.cancel_jobs, add="+")

        content = ttk.Frame(self)
        content.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(content, highlightthickness=0, background="#e5e9ec", takefocus=True)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", lambda _event: self.canvas.focus_set())
        self.canvas.bind("<MouseWheel>", self.scroll)
        self.canvas.bind("<Shift-MouseWheel>", lambda event: self.scroll(event, horizontal=True))
        for event in ("<Button-4>", "<Button-5>"):
            self.canvas.bind(event, self.scroll)
        for event in ("<Shift-Button-4>", "<Shift-Button-5>"):
            self.canvas.bind(event, lambda event: self.scroll(event, horizontal=True))
        for key, horizontal, amount, unit in (
            ("<Left>", True, -1, "units"), ("<Right>", True, 1, "units"),
            ("<Up>", False, -1, "units"), ("<Down>", False, 1, "units"),
            ("<Prior>", False, -1, "pages"), ("<Next>", False, 1, "pages"),
        ):
            self.canvas.bind(key, lambda _event, h=horizontal, n=amount, u=unit: self.scroll_by(h, n, u))
        self.canvas.bind("<Configure>", self.schedule_resize)

    def icon_button(self, parent, label, command, **options):
        button = ttk.Button(parent, text=label, command=command, compound="image", width=3, **options)
        for event in ("<Enter>", "<FocusIn>"):
            button.bind(event, lambda _event: self.icon_hint.set(label), add="+")
        for event in ("<Leave>", "<FocusOut>"):
            button.bind(event, lambda _event: self.icon_hint.set(""), add="+")
        return button

    def schedule_icons(self, _event=None):
        if self.icon_job is None:
            self.icon_job = self.after_idle(self.refresh_icons)

    def refresh_icons(self):
        self.icon_job = None
        appearance = getattr(self._root(), "_appearance_controller", None)
        dark = appearance is not None and appearance.dark
        normal, disabled = (DARK_TEXT, DARK_DISABLED) if dark else ("#315d8a", "#999999")
        for name, button in self.icon_buttons.items():
            images = (help_icon(self, name, normal), help_icon(self, name, disabled))
            button.configure(image=(images[0], "disabled", images[1]))
            self.icons[name] = images

    def wrap_status(self):
        self.status_job = None
        width = self.status_row.winfo_width()
        if width > 1:
            self.status_label.configure(wraplength=max(1, width - self.hint_label.winfo_reqwidth() - 8))

    def schedule_status_wrap(self, *_args):
        if self.status_job is None:
            self.status_job = self.after_idle(self.wrap_status)

    def cancel_jobs(self, event):
        if event.widget is self:
            for job in (self.icon_job, self.status_job, self.resize_job):
                if job is not None:
                    self.after_cancel(job)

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
            with Image.open(io.BytesIO(data)) as source:
                image = source.copy()
        except (OSError, zipfile.BadZipFile, KeyError, ValueError) as exc:
            self.status.set(f"Could not open guide page {number}: {exc}. Check the installation and reload the guide.")
            return False
        previous_image, previous_page = self.page_image, self.page_number
        self.page_image, self.page_number = image, number
        if not self.show_image():
            self.page_image, self.page_number = previous_image, previous_page
            return False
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

    def schedule_resize(self, _event):
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
        self.resize_job = self.after_idle(self.resize_image)

    def resize_image(self):
        self.resize_job = None
        self.show_image(reset_scroll=False)

    def show_image(self, *, reset_scroll=True):
        if self.page_image is None:
            return False
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width <= 1 or height <= 1:
            return True
        page_width, page_height = self.page_image.size
        scale = min(width / page_width, height / page_height) * (2 if self.large.get() else 1)
        image_width = max(1, round(page_width * scale))
        image_height = max(1, round(page_height * scale))
        x_view = self.canvas.xview()[0] if not reset_scroll else 0
        y_view = self.canvas.yview()[0] if not reset_scroll else 0
        try:
            resized = self.page_image.resize((image_width, image_height), Image.Resampling.LANCZOS)
            image = ImageTk.PhotoImage(resized, master=self)
        except (OSError, ValueError, tk.TclError) as exc:
            self.status.set(f"Could not display guide page {self.page_number}: {exc}. Try reloading the guide.")
            return False
        self.display_image = image
        self.canvas.delete("all")
        self.canvas.create_image(max(0, (width - image_width) // 2), max(0, (height - image_height) // 2),
                                 image=self.display_image, anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, max(width, image_width), max(height, image_height)))
        self.canvas.xview_moveto(x_view)
        self.canvas.yview_moveto(y_view)
        return True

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

    def scroll_by(self, horizontal, amount, unit="units"):
        (self.canvas.xview_scroll if horizontal else self.canvas.yview_scroll)(amount, unit)
        return "break"

    def scroll(self, event, *, horizontal=False):
        if event.num in (4, 5):
            amount = -1 if event.num == 4 else 1
        else:
            amount = -int(event.delta / 120)
            if not amount and event.delta:
                amount = -1 if event.delta > 0 else 1
        return self.scroll_by(horizontal, amount)
