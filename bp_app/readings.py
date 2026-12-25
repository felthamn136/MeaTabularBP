"""Shared reading fields and normalization."""

import re
from datetime import datetime


FIELDS = ("datetime", "sys", "dia", "bpm", "mov", "ihb")


def measurement_warnings(systolic, diastolic, pulse):
    numbers = []
    for value in (systolic, diastolic, pulse):
        if type(value) is int:
            numbers.append(value)
        elif isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value):
            try:
                numbers.append(int(value))
            except ValueError:
                return ("A measurement value is outside the supported whole-number range.",)
        else:
            return ("A measurement value is not a whole number.",)
    warnings = []
    if any(value <= 0 for value in numbers):
        warnings.append("A measurement value is zero or negative.")
    if numbers[0] <= numbers[1]:
        warnings.append("Systolic is not greater than diastolic.")
    return tuple(warnings)


def normalize_reading(row):
    if len(row) != len(FIELDS):
        raise ValueError("A reading must contain all six fields.")
    try:
        timestamp = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
        return (timestamp, *(int(value) for value in row[1:]))
    except (TypeError, ValueError) as exc:
        raise ValueError("A reading has an invalid timestamp or numeric value.") from exc
