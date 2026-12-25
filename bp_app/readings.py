"""Shared reading fields and normalization."""

from datetime import datetime


FIELDS = ("datetime", "sys", "dia", "bpm", "mov", "ihb")


def normalize_reading(row):
    if len(row) != len(FIELDS):
        raise ValueError("A reading must contain all six fields.")
    try:
        timestamp = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
        return (timestamp, *(int(value) for value in row[1:]))
    except (TypeError, ValueError) as exc:
        raise ValueError("A reading has an invalid timestamp or numeric value.") from exc
