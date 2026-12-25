"""Locally stored patient details with optimistic concurrency."""

import re
import uuid
from contextlib import closing
from dataclasses import astuple, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from .date_picker import format_custom_date
from .schema import connect_database, database_available, initialize_database


class PersonalDetailsConflictError(RuntimeError):
    """The saved patient details changed since they were loaded."""


@dataclass(frozen=True)
class PersonalDetails:
    name: str
    date_of_birth: str
    address_line_1: str
    address_line_2: str
    town_city: str
    county: str
    postcode: str
    telephone: str
    email: str
    chi_number: str
    health_reference: str

    def values(self):
        return astuple(self)

    def display_values(self):
        values = list(self.values())
        values[1] = format_custom_date(date.fromisoformat(self.date_of_birth))
        return tuple(values)


@dataclass(frozen=True)
class PersonalDetailsSnapshot:
    details: Optional[PersonalDetails]
    revision: Optional[str]


def validate_personal_details(details: PersonalDetails):
    values = details.values()
    if any(not isinstance(value, str) or value != value.strip() for value in values):
        raise ValueError("Personal details must be text without surrounding whitespace.")
    if any(any(ord(character) < 32 or ord(character) == 127 for character in value) for value in values):
        raise ValueError("Personal details must not contain control characters.")
    if any(not values[index] for index in (0, 1, 2, 4, 6, 7)):
        raise ValueError("Complete all fields marked with an asterisk.")
    try:
        birth = date.fromisoformat(details.date_of_birth)
    except ValueError as exc:
        raise ValueError("Enter a valid date of birth in DD/MM/YYYY format.") from exc
    if details.date_of_birth != birth.isoformat() or birth > date.today():
        raise ValueError("Date of birth must be a valid date that is not in the future.")


def parse_personal_details(values):
    values = tuple(value.strip() for value in values)
    if len(values) != 11:
        raise ValueError("Enter all personal details fields.")
    if any(not values[index] for index in (0, 1, 2, 4, 6, 7)):
        raise ValueError("Complete all fields marked with an asterisk.")
    try:
        if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", values[1]):
            raise ValueError
        birth = datetime.strptime(values[1], "%d/%m/%Y").date()
    except ValueError as exc:
        raise ValueError("Enter a valid date of birth in DD/MM/YYYY format.") from exc
    details = PersonalDetails(values[0], birth.isoformat(), *values[2:])
    validate_personal_details(details)
    return details


def load_personal_details(database: Path) -> PersonalDetailsSnapshot:
    if not database_available(database):
        return PersonalDetailsSnapshot(None, None)
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        row = connection.execute(
            """SELECT name, date_of_birth, address_line_1, address_line_2, town_city, county,
                      postcode, telephone, email, chi_number, health_reference, revision
               FROM personal_details WHERE id = 1"""
        ).fetchone()
    if row is None:
        return PersonalDetailsSnapshot(None, None)
    details = PersonalDetails(*row[:11])
    validate_personal_details(details)
    return PersonalDetailsSnapshot(details, row[11])


def save_personal_details(
    database: Path, snapshot: PersonalDetailsSnapshot, details: PersonalDetails,
) -> PersonalDetailsSnapshot:
    validate_personal_details(details)
    initialize_database(database)
    revision = uuid.uuid4().hex
    with closing(connect_database(database)) as connection:
        with connection:
            if snapshot.revision is None:
                cursor = connection.execute(
                    """INSERT INTO personal_details
                       (id, name, date_of_birth, address_line_1, address_line_2, town_city, county,
                        postcode, telephone, email, chi_number, health_reference, revision)
                       SELECT 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                       WHERE NOT EXISTS (SELECT 1 FROM personal_details WHERE id = 1)""",
                    (*details.values(), revision),
                )
            else:
                cursor = connection.execute(
                    """UPDATE personal_details SET name = ?, date_of_birth = ?, address_line_1 = ?,
                       address_line_2 = ?, town_city = ?, county = ?, postcode = ?, telephone = ?,
                       email = ?, chi_number = ?, health_reference = ?, revision = ?,
                       updated_utc = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                       WHERE id = 1 AND revision = ?""",
                    (*details.values(), revision, snapshot.revision),
                )
            if cursor.rowcount != 1:
                raise PersonalDetailsConflictError(
                    "Personal details changed in another window. Your entries have been kept; "
                    "use Cancel Details Changes to reload the saved details."
                )
    return PersonalDetailsSnapshot(details, revision)
