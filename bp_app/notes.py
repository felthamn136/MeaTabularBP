"""Optional measurement notes with optimistic concurrency."""

import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .schema import connect_database, initialize_database


class NoteConflictError(RuntimeError):
    """The saved note changed since it was loaded."""


@dataclass(frozen=True)
class NoteSnapshot:
    reading_id: int
    text: str
    revision: Optional[str]


def open_notes_database(database: Path):
    if not database.is_file():
        raise FileNotFoundError(f"Readings database not found: {database}")
    initialize_database(database)


def load_note(database: Path, timestamp: str) -> NoteSnapshot:
    open_notes_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        row = connection.execute(
            """SELECT r.reading_id, n.note_text, n.revision
               FROM readings AS r LEFT JOIN measurement_notes AS n ON n.reading_id = r.reading_id
               WHERE r.datetime = ?""",
            (timestamp,),
        ).fetchone()
    if row is None:
        raise ValueError("The selected reading no longer exists.")
    return NoteSnapshot(row[0], row[1] if row[2] is not None else "", row[2])


def save_note(database: Path, snapshot: NoteSnapshot, text: str) -> NoteSnapshot:
    if not text.strip():
        raise ValueError("Enter a note, or use Delete Note to remove an existing note.")
    open_notes_database(database)
    revision = uuid.uuid4().hex
    with closing(connect_database(database)) as connection:
        with connection:
            if snapshot.revision is None:
                cursor = connection.execute(
                    """INSERT INTO measurement_notes (reading_id, note_text, revision)
                       SELECT ?, ?, ?
                       WHERE NOT EXISTS (SELECT 1 FROM measurement_notes WHERE reading_id = ?)""",
                    (snapshot.reading_id, text, revision, snapshot.reading_id),
                )
            else:
                cursor = connection.execute(
                    """UPDATE measurement_notes
                       SET note_text = ?, revision = ?,
                           updated_utc = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                       WHERE reading_id = ? AND revision = ?""",
                    (text, revision, snapshot.reading_id, snapshot.revision),
                )
            if cursor.rowcount != 1:
                raise NoteConflictError("This note changed in another window. Your unsaved text has been kept.")
    return NoteSnapshot(snapshot.reading_id, text, revision)


def delete_note(database: Path, snapshot: NoteSnapshot) -> NoteSnapshot:
    if snapshot.revision is None:
        raise ValueError("There is no saved note to delete.")
    open_notes_database(database)
    with closing(connect_database(database)) as connection:
        with connection:
            cursor = connection.execute(
                "DELETE FROM measurement_notes WHERE reading_id = ? AND revision = ?",
                (snapshot.reading_id, snapshot.revision),
            )
            if cursor.rowcount != 1:
                raise NoteConflictError("This note changed in another window. Your unsaved text has been kept.")
    return NoteSnapshot(snapshot.reading_id, "", None)
