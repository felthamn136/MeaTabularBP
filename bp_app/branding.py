"""Shared branding for the application window and tabs."""

from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk


def set_application_icon(root):
    icon_path = Path(__file__).resolve().parent / "assets" / "mea_tabula_application_icon.png"
    try:
        with Image.open(icon_path) as source:
            source = source.convert("RGBA")
            icons = [
                ImageTk.PhotoImage(source.resize((size, size), Image.Resampling.LANCZOS), master=root)
                for size in (16, 32, 48, 64, 128, 256)
            ]
        root.iconphoto(True, *icons)
    except (OSError, ValueError, tk.TclError) as exc:
        messagebox.showwarning("Could not load application icon", str(exc), parent=root)
    else:
        root._application_icons = icons


def create_brand_label(parent, image):
    if image is None:
        return None
    label = ttk.Label(parent, image=image, padding=0, borderwidth=0)
    label.image = image
    return label
