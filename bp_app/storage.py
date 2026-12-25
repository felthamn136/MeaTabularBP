"""SQLite persistence for blood pressure readings."""

from contextlib import closing

from .readings import normalize_reading
from .schema import connect_database, initialize_database


def stored_readings(connection):
    return connection.execute(
        """SELECT r.datetime, r.sys, r.dia, r.bpm,
                  CASE WHEN m.reading_id IS NOT NULL THEN '' ELSE r.mov END,
                  CASE WHEN m.reading_id IS NOT NULL THEN '' ELSE r.ihb END
           FROM readings r LEFT JOIN manual_readings m ON m.reading_id = r.reading_id
           ORDER BY r.datetime"""
    ).fetchall()


def load_archive(path):
    if not path.exists():
        return []
    initialize_database(path)
    with closing(connect_database(path, read_only=True)) as connection:
        return stored_readings(connection)


def archive_readings(path, rows):
    normalized = [normalize_reading(row) for row in rows]
    initialize_database(path)
    with closing(connect_database(path)) as connection:
        with connection:
            added = duplicates = conflicts = 0
            for row in normalized:
                cursor = connection.execute(
                    """INSERT INTO readings (datetime, sys, dia, bpm, mov, ihb)
                       VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(datetime) DO NOTHING""",
                    row,
                )
                if cursor.rowcount:
                    added += 1
                else:
                    existing = connection.execute(
                        "SELECT sys, dia, bpm, mov, ihb FROM readings WHERE datetime = ?",
                        (row[0],),
                    ).fetchone()
                    if existing == row[1:]:
                        duplicates += 1
                    else:
                        conflicts += 1
            readings = stored_readings(connection)
    return readings, added, duplicates, conflicts
