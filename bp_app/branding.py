"""Shared dashboard branding for application tabs."""

from tkinter import ttk


def create_brand_label(parent, image):
    if image is None:
        return None
    label = ttk.Label(parent, image=image, padding=0, borderwidth=0)
    label.image = image
    return label
