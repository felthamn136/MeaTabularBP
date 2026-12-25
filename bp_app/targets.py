"""Personal blood pressure targets with optimistic concurrency."""

import re
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .schema import connect_database, database_available, initialize_database


class TargetConflictError(RuntimeError):
    """The saved targets changed since they were loaded."""


@dataclass(frozen=True)
class Targets:
    systolic_lower: int
    systolic_upper: int
    diastolic_lower: int
    diastolic_upper: int

    def values(self):
        return (self.systolic_lower, self.systolic_upper, self.diastolic_lower, self.diastolic_upper)


@dataclass(frozen=True)
class TargetSnapshot:
    targets: Optional[Targets]
    revision: Optional[str]


def validate_targets(targets: Targets):
    if any(type(value) is not int or not 1 <= value <= 9223372036854775807 for value in targets.values()):
        raise ValueError("Enter four positive whole numbers that fit in the database.")
    if targets.systolic_lower > targets.systolic_upper:
        raise ValueError("Systolic lower must not be greater than systolic upper.")
    if targets.diastolic_lower > targets.diastolic_upper:
        raise ValueError("Diastolic lower must not be greater than diastolic upper.")


def parse_targets(values) -> Targets:
    values = tuple(value.strip() for value in values)
    if len(values) != 4 or any(not re.fullmatch(r"[0-9]{1,19}", value) for value in values):
        raise ValueError("Enter all four range limits as positive whole numbers.")
    targets = Targets(*(int(value) for value in values))
    validate_targets(targets)
    return targets


def load_targets(database: Path) -> TargetSnapshot:
    if not database_available(database):
        return TargetSnapshot(None, None)
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        row = connection.execute(
            """SELECT systolic_lower, systolic_upper, diastolic_lower, diastolic_upper, revision
               FROM personal_targets WHERE id = 1"""
        ).fetchone()
    return TargetSnapshot(Targets(*row[:4]), row[4]) if row is not None else TargetSnapshot(None, None)


def save_targets(database: Path, snapshot: TargetSnapshot, targets: Targets) -> TargetSnapshot:
    validate_targets(targets)
    initialize_database(database)
    revision = uuid.uuid4().hex
    with closing(connect_database(database)) as connection:
        with connection:
            if snapshot.revision is None:
                cursor = connection.execute(
                    """INSERT INTO personal_targets
                           (id, systolic_lower, systolic_upper, diastolic_lower, diastolic_upper, revision)
                       SELECT 1, ?, ?, ?, ?, ?
                       WHERE NOT EXISTS (SELECT 1 FROM personal_targets WHERE id = 1)""",
                    (*targets.values(), revision),
                )
            else:
                cursor = connection.execute(
                    """UPDATE personal_targets
                       SET systolic_lower = ?, systolic_upper = ?, diastolic_lower = ?, diastolic_upper = ?,
                           revision = ?, updated_utc = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                       WHERE id = 1 AND revision = ?""",
                    (*targets.values(), revision, snapshot.revision),
                )
            if cursor.rowcount != 1:
                raise TargetConflictError(
                    "Ranges changed in another window. Your entries have been kept; "
                    "use Cancel Changes to reload the saved ranges."
                )
    return TargetSnapshot(targets, revision)
