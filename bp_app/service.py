"""Coordinate device transfers and persistent storage."""

from .omblepy_adapter import download_readings
from .storage import archive_readings


def transfer_readings(folder, data_folder, address, database):
    rows = download_readings(folder, data_folder, address)
    return archive_readings(database, rows)
