"""A small Tkinter calendar for selecting a single date."""

import calendar
from datetime import date
import tkinter as tk
from tkinter import messagebox, ttk

from .appearance import apply_popup_appearance


def format_custom_date(value):
    return f"{value.day:02d}/{value.month:02d}/{value.year:04d}"


class DatePicker:
    def __init__(self, parent, initial, on_select, anchor):
        self.on_select = on_select
        self.year = initial.year
        self.month = initial.month
        self.window = tk.Toplevel(parent)
        self.window.withdraw()
        self.window.title("Select date")
        self.window.transient(parent)
        self.window.resizable(False, False)
        self.window.bind("<Escape>", lambda _event: self.window.destroy())
        self.window.bind("<Destroy>", self.release_variables)

        controls = ttk.Frame(self.window, padding=8)
        controls.pack(fill="x")
        self.previous_button = ttk.Button(controls, text="<", width=3, command=lambda: self.shift_month(-1))
        self.previous_button.pack(side="left")
        self.month_dropdown = ttk.Combobox(
            controls, values=tuple(calendar.month_name[1:]), width=12, state="readonly"
        )
        self.month_dropdown.current(self.month - 1)
        self.month_dropdown.bind("<<ComboboxSelected>>", self.show_month)
        self.month_dropdown.pack(side="left", padx=5)
        self.year_value = tk.StringVar(value=str(self.year))
        self.year_spinbox = ttk.Spinbox(
            controls, from_=1, to=9999, width=6, state="readonly",
            textvariable=self.year_value, command=self.show_month,
        )
        self.year_spinbox.pack(side="left")
        self.next_button = ttk.Button(controls, text=">", width=3, command=lambda: self.shift_month(1))
        self.next_button.pack(side="left", padx=(5, 0))

        self.days = ttk.Frame(self.window, padding=(8, 0, 8, 8))
        self.days.pack()
        self.day_buttons = {}
        self.show_month()
        self.cancel_button = ttk.Button(self.window, text="Cancel", command=self.window.destroy)
        self.cancel_button.pack(pady=(0, 8))
        apply_popup_appearance(self.window)
        self.position_window(anchor)
        self.window.grab_set()

    def position_window(self, anchor):
        anchor.update_idletasks()
        self.window.update_idletasks()
        x = anchor.winfo_rootx() - 12
        y = anchor.winfo_rooty() + anchor.winfo_height()
        self.window.geometry(f"+{x}+{y}")
        self.window.deiconify()
        self.window.update_idletasks()

        left, top = anchor.winfo_vrootx(), anchor.winfo_vrooty()
        right = left + anchor.winfo_vrootwidth()
        bottom = top + anchor.winfo_vrootheight()
        if left <= anchor.winfo_rootx() < right and top <= anchor.winfo_rooty() < bottom:
            border = max(0, self.window.winfo_rootx() - self.window.winfo_x())
            title_height = max(0, self.window.winfo_rooty() - self.window.winfo_y())
            width = self.window.winfo_width() + 2 * border
            height = self.window.winfo_height() + title_height + border
            x = max(left, min(x, right - width))
            if y + height > bottom:
                y = max(top, anchor.winfo_rooty() - height)
            self.window.geometry(f"+{x}+{y}")

    def show_month(self, _event=None):
        try:
            year = int(self.year_value.get())
            month = self.month_dropdown.current() + 1
            if not 1 <= year <= 9999 or not 1 <= month <= 12:
                raise ValueError
        except ValueError:
            self.year_value.set(str(self.year))
            self.month_dropdown.current(self.month - 1)
            messagebox.showerror("Invalid date", "Choose a valid month and year.", parent=self.window)
            return
        self.year, self.month = year, month
        self.previous_button.configure(state="disabled" if (year, month) == (1, 1) else "normal")
        self.next_button.configure(state="disabled" if (year, month) == (9999, 12) else "normal")
        for child in self.days.winfo_children():
            child.destroy()
        for column, name in enumerate(calendar.day_abbr):
            ttk.Label(self.days, text=name, width=4, anchor="center").grid(row=0, column=column)
        self.day_buttons = {}
        for row, week in enumerate(calendar.Calendar(firstweekday=0).monthdayscalendar(year, month), start=1):
            for column, day in enumerate(week):
                if day:
                    button = ttk.Button(self.days, text=str(day), width=4, command=lambda day=day: self.select(day))
                    button.grid(row=row, column=column, padx=1, pady=1)
                    self.day_buttons[day] = button

    def shift_month(self, delta):
        year, month = self.year, self.month + delta
        if month == 0:
            year, month = year - 1, 12
        elif month == 13:
            year, month = year + 1, 1
        self.year_value.set(str(year))
        self.month_dropdown.current(month - 1)
        self.show_month()

    def select(self, day):
        self.on_select(date(self.year, self.month, day))
        self.window.destroy()

    def release_variables(self, event):
        if event.widget is self.window:
            self.on_select = None
            del self.year_value
