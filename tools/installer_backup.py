"""Create a checked database snapshot before installing Mea Tabula."""

import argparse
import os
import sqlite3
import sys
import uuid
from pathlib import Path

from bp_app.paths import copy_database
from bp_app.schema import database_available


def backup_before_install(home, data_root):
    primary = home / "SQLite_UserDate" / "readings.sqlite3"
    legacy = data_root / "readings.sqlite3"
    primary_available = database_available(primary)
    if not primary_available and (data_root / ".primary-database-required").exists():
        raise FileNotFoundError(
            f"The existing readings database is missing: {primary}. "
            "Restore a verified backup before installing."
        )
    source = primary if primary_available else legacy
    if not database_available(source):
        return None
    backup = source.with_name(f"{source.stem}.pre-installer-{uuid.uuid4().hex}.sqlite3")
    copy_database(source, backup)
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--error-file", type=Path, required=True)
    args = parser.parse_args()
    home = Path.home()
    local_appdata = os.environ.get("LOCALAPPDATA")
    data_root = (
        Path(local_appdata) / "MeaTabularBP" if local_appdata else home / ".mea-tabular-bp"
    ) / "readings"
    try:
        backup_before_install(home, data_root)
    except (OSError, sqlite3.Error) as exc:
        args.error_file.write_text(str(exc), encoding="utf-8")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
