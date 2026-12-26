"""SQLite persistence for blood pressure readings."""

from contextlib import closing

from .automatic_sessions import assign_new_device_readings
from .readings import normalize_reading
from .schema import connect_database, database_available, initialize_database


def stored_readings(connection):
    return connection.execute(
        """SELECT r.datetime, r.sys, r.dia, r.bpm,
                  CASE WHEN m.reading_id IS NOT NULL OR i.movement_recorded = 0 THEN '' ELSE r.mov END,
                  CASE WHEN m.reading_id IS NOT NULL OR i.heartbeat_recorded = 0 THEN '' ELSE r.ihb END
           FROM readings r LEFT JOIN manual_readings m ON m.reading_id = r.reading_id
           LEFT JOIN imported_readings i ON i.reading_id = r.reading_id
           ORDER BY r.datetime"""
    ).fetchall()


def load_archive(path):
    if not database_available(path):
        return []
    initialize_database(path)
    with closing(connect_database(path, read_only=True)) as connection:
        return stored_readings(connection)


def reading_source(path, timestamp):
    with closing(connect_database(path, read_only=True)) as connection:
        row = connection.execute(
            """SELECT CASE WHEN m.reading_id IS NOT NULL THEN 'manual'
                           WHEN i.reading_id IS NOT NULL THEN 'csv'
                           ELSE 'device' END
               FROM readings r
               LEFT JOIN manual_readings m ON m.reading_id = r.reading_id
               LEFT JOIN imported_readings i ON i.reading_id = r.reading_id
               WHERE r.datetime = ?""",
            (timestamp,),
        ).fetchone()
    if row is None:
        raise ValueError("The selected reading no longer exists.")
    return row[0]


def count_unassigned_device_readings(path):
    with closing(connect_database(path, read_only=True)) as connection:
        return connection.execute(
            """SELECT COUNT(*) FROM readings r
               LEFT JOIN session_readings sr ON sr.reading_id = r.reading_id
               LEFT JOIN manual_readings m ON m.reading_id = r.reading_id
               LEFT JOIN imported_readings i ON i.reading_id = r.reading_id
               WHERE sr.reading_id IS NULL AND m.reading_id IS NULL AND i.reading_id IS NULL"""
        ).fetchone()[0]


def archive_readings(path, rows):
    normalized = [normalize_reading(row) for row in rows]
    initialize_database(path)
    with closing(connect_database(path)) as connection:
        with connection:
            added = duplicates = conflicts = 0
            added_readings = []
            for row in normalized:
                cursor = connection.execute(
                    """INSERT INTO readings (datetime, sys, dia, bpm, mov, ihb)
                       VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(datetime) DO NOTHING""",
                    row,
                )
                if cursor.rowcount:
                    added += 1
                    added_readings.append((cursor.lastrowid, row[0]))
                else:
                    existing = connection.execute(
                        "SELECT sys, dia, bpm, mov, ihb FROM readings WHERE datetime = ?",
                        (row[0],),
                    ).fetchone()
                    if existing == row[1:]:
                        duplicates += 1
                    else:
                        conflicts += 1
            assign_new_device_readings(connection, added_readings)
            readings = stored_readings(connection)
    return readings, added, duplicates, conflicts
