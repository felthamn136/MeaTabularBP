"""Locally stored GP practice details with optimistic concurrency."""

import uuid
from contextlib import closing
from dataclasses import astuple, dataclass
from pathlib import Path
from typing import Optional

from .schema import connect_database, database_available, initialize_database


class GPDetailsConflictError(RuntimeError):
    """The saved practice details changed since they were loaded."""


@dataclass(frozen=True)
class GPDetails:
    practitioner_name: str
    practice_name: str
    address_line_1: str
    address_line_2: str
    town_city: str
    county: str
    postcode: str
    telephone: str
    email: str

    def values(self):
        return astuple(self)


@dataclass(frozen=True)
class GPDetailsSnapshot:
    details: Optional[GPDetails]
    revision: Optional[str]


def validate_gp_details(details: GPDetails):
    values = details.values()
    if any(not isinstance(value, str) or value != value.strip() for value in values):
        raise ValueError("GP practice details must be text without surrounding whitespace.")
    if any(any(ord(character) < 32 or ord(character) == 127 for character in value) for value in values):
        raise ValueError("GP practice details must not contain control characters.")


def parse_gp_details(values):
    values = tuple(value.strip() for value in values)
    if len(values) != 9:
        raise ValueError("Enter the GP practice details fields.")
    details = GPDetails(*values)
    validate_gp_details(details)
    return details


def load_gp_details(database: Path) -> GPDetailsSnapshot:
    if not database_available(database):
        return GPDetailsSnapshot(None, None)
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        row = connection.execute(
            """SELECT practitioner_name, practice_name, address_line_1, address_line_2, town_city, county,
                      postcode, telephone, email, revision FROM gp_details WHERE id = 1"""
        ).fetchone()
    if row is None:
        return GPDetailsSnapshot(None, None)
    details = GPDetails(*row[:9])
    validate_gp_details(details)
    return GPDetailsSnapshot(details, row[9])


def save_gp_details(database: Path, snapshot: GPDetailsSnapshot, details: GPDetails) -> GPDetailsSnapshot:
    validate_gp_details(details)
    initialize_database(database)
    revision = uuid.uuid4().hex
    with closing(connect_database(database)) as connection:
        with connection:
            if snapshot.revision is None:
                cursor = connection.execute(
                    """INSERT INTO gp_details
                       (id, practitioner_name, practice_name, address_line_1, address_line_2, town_city, county,
                        postcode, telephone, email, revision)
                       SELECT 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                       WHERE NOT EXISTS (SELECT 1 FROM gp_details WHERE id = 1)""",
                    (*details.values(), revision),
                )
            else:
                cursor = connection.execute(
                    """UPDATE gp_details SET practitioner_name = ?, practice_name = ?, address_line_1 = ?, address_line_2 = ?,
                       town_city = ?, county = ?, postcode = ?, telephone = ?, email = ?, revision = ?,
                       updated_utc = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                       WHERE id = 1 AND revision = ?""",
                    (*details.values(), revision, snapshot.revision),
                )
            if cursor.rowcount != 1:
                raise GPDetailsConflictError(
                    "GP practice details changed in another window. Your entries have been kept; "
                    "use Cancel GP Changes to reload the saved details."
                )
    return GPDetailsSnapshot(details, revision)
