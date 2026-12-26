"""User data paths and safe relocation of existing SQLite files."""

import filecmp
import shutil
import sqlite3
from contextlib import closing

from .schema import CURRENT_READING_COLUMNS, READING_COLUMNS, database_available, validate_current_database


def user_data_locations(home, local_appdata, *, beta=False):
    database_home = home / "MeaTabula-Beta" if beta else home
    app_folder = "MeaTabularBP-Beta" if beta else "MeaTabularBP"
    fallback = ".mea-tabular-bp-beta" if beta else ".mea-tabular-bp"
    data_root = (local_appdata / app_folder if local_appdata else home / fallback) / "readings"
    return database_home, data_root


def verify_database(connection):
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise sqlite3.DatabaseError("SQLite integrity check failed during relocation.")
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise sqlite3.DatabaseError("SQLite foreign-key check failed during relocation.")


def verify_readings_table(connection):
    columns = tuple(
        (row[1], row[2].upper(), row[3], row[5])
        for row in connection.execute("PRAGMA table_info(readings)")
    )
    if columns not in (READING_COLUMNS, CURRENT_READING_COLUMNS):
        raise sqlite3.DatabaseError("Previous database does not contain a recognized readings table.")


def copy_backup(source, destination):
    try:
        output = destination.open("xb")
    except FileExistsError:
        if not destination.is_file() or not filecmp.cmp(source, destination, shallow=False):
            raise FileExistsError(f"Existing backup differs; it was not overwritten: {destination}")
        with closing(sqlite3.connect(destination.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            verify_database(connection)
        return
    complete = False
    try:
        with output, source.open("rb") as input_file:
            shutil.copyfileobj(input_file, output)
        with closing(sqlite3.connect(destination.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            verify_database(connection)
        complete = True
    finally:
        if not complete:
            destination.unlink(missing_ok=True)


def copy_database(source, destination):
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original:
        verify_database(original)
        verify_readings_table(original)
        with destination.open("xb"):
            pass
        complete = False
        try:
            with closing(sqlite3.connect(destination)) as copied:
                original.backup(copied)
                verify_database(copied)
                verify_readings_table(copied)
            complete = True
        finally:
            if not complete:
                destination.unlink(missing_ok=True)


def create_user_backup(source, destination):
    if not database_available(source):
        raise FileNotFoundError(f"Readings database not found: {source}")
    copy_database(source, destination)
    try:
        validate_current_database(destination)
    except (OSError, sqlite3.Error):
        try:
            destination.unlink(missing_ok=True)
        except OSError as exc:
            raise OSError(f"Invalid backup could not be removed: {destination}") from exc
        raise


def prepare_database_path(home, legacy_folder):
    folder = home / "SQLite_UserDate"
    destination = folder / "readings.sqlite3"
    legacy = legacy_folder / "readings.sqlite3"
    lock = folder / ".readings-relocation.lock"
    database_available(destination)
    if (legacy_folder / ".primary-database-required").exists() and not destination.is_file():
        raise FileNotFoundError(
            f"The existing readings database is missing: {destination}. "
            "Do not create a new database; restore a verified backup."
        )
    if legacy.exists() and not legacy.is_file():
        raise OSError(f"Previous database path is not a file: {legacy}")
    if not legacy.is_file():
        if lock.exists():
            raise OSError(f"Database relocation is already in progress or needs attention: {lock}")
        if destination.exists() and not destination.is_file():
            raise OSError(f"Database path is not a file: {destination}")
        return destination

    folder.mkdir(parents=True, exist_ok=True)
    try:
        with lock.open("x"):
            pass
    except FileExistsError as exc:
        raise OSError(f"Database relocation is already in progress or needs attention: {lock}") from exc
    try:
        if destination.exists():
            if not destination.is_file():
                raise OSError(f"Database path is not a file: {destination}")
            return destination
        for pattern in (
            "readings.pre-sessions-*.sqlite3", "readings.pre-reading-id-*.sqlite3",
            "readings.pre-notes-*.sqlite3", "readings.pre-targets-*.sqlite3",
            "readings.pre-session-lifecycle-*.sqlite3", "readings.pre-personal-details-*.sqlite3",
            "readings.pre-gp-details-*.sqlite3", "readings.pre-gp-name-*.sqlite3",
            "readings.pre-medication-*.sqlite3", "readings.pre-manual-readings-*.sqlite3",
            "readings.pre-csv-import-*.sqlite3", "readings.pre-auto-sessions-*.sqlite3",
        ):
            for backup in sorted(legacy_folder.glob(pattern)):
                if backup.is_file():
                    copy_backup(backup, folder / backup.name)
        copy_database(legacy, destination)
        return destination
    finally:
        lock.unlink()
