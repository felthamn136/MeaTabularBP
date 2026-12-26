"""Display readings retrieved from an already-paired Omron Evolv."""

import argparse
import os
import sqlite3
import sys
import uuid
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

from bp_app.branding import set_application_icon
from bp_app.display import ReadingDisplay
from bp_app.omblepy_adapter import DEVICE_ADDRESS as DEVICE_ADDRESS
from bp_app.omblepy_adapter import download_readings as download_readings
from bp_app.omblepy_adapter import load_readings as load_readings
from bp_app.paths import prepare_database_path, user_data_locations
from bp_app.preview_files import cleanup_abandoned_previews
from bp_app.readings import FIELDS as FIELDS
from bp_app.readings import normalize_reading as normalize_reading
from bp_app.schema import initialize_database, mark_database_required, validate_current_database
from bp_app.storage import archive_readings as archive_readings
from bp_app.storage import load_archive as load_archive
from bp_app.storage import stored_readings as stored_readings


def new_test_folder(data_root):
    return data_root / "tests" / uuid.uuid4().hex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    local_appdata = os.environ.get("LOCALAPPDATA")
    database_home, data_root = user_data_locations(
        Path.home(), Path(local_appdata) if local_appdata else None,
        beta=getattr(sys, "frozen", False),
    )
    data_folder = new_test_folder(data_root)
    default_folder = Path(__file__).resolve().parent / "omblepy"
    parser.add_argument("--omblepy", type=Path, default=default_folder, help="Folder containing omblepy.py")
    args = parser.parse_args()
    root = tk.Tk()
    root.withdraw()
    set_application_icon(root)
    try:
        database = prepare_database_path(database_home, data_root)
        initialize_database(database)
        validate_current_database(database)
        mark_database_required(database, data_root)
    except (OSError, sqlite3.Error) as exc:
        messagebox.showerror("Could not locate readings database", str(exc), parent=root)
        root.destroy()
        raise SystemExit(1) from exc
    try:
        failures = cleanup_abandoned_previews(database)
    except (OSError, sqlite3.Error) as exc:
        failures = [str(exc)]
    if failures:
        messagebox.showwarning(
            "Could not remove temporary previews",
            "Close any PDF viewers and check these files, which may contain patient information:\n\n"
            + "\n".join(failures),
            parent=root,
        )
    root.deiconify()
    ReadingDisplay(root, args.omblepy, data_folder, database)
    root.mainloop()


if __name__ == "__main__":
    main()
