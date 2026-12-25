"""Coordinate device transfers and persistent storage."""

from .omblepy_adapter import download_readings
from .device_connection import DEFAULT_MODEL
from .storage import archive_readings


def transfer_readings(folder, data_folder, address, database, *, on_progress=None, model=DEFAULT_MODEL):
    rows = download_readings(folder, data_folder, address, model)
    if on_progress is not None:
        on_progress("saving")
    result = archive_readings(database, rows)
    if on_progress is not None:
        on_progress("updating")
    return result
