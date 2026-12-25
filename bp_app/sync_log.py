"""Privacy-conscious, persistent synchronisation error log."""

import json
import re
import sqlite3
import subprocess
from datetime import datetime, timezone


def sync_log_path(database):
    return database.with_name("sync-errors.log")


def append_sync_error(database, stage, error, description):
    entry = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "stage": stage,
        "error_type": type(error).__name__,
        "description": description,
    }
    if isinstance(error, subprocess.TimeoutExpired):
        entry["timeout_seconds"] = error.timeout
    sqlite_code = getattr(error, "sqlite_errorname", None)
    if isinstance(error, sqlite3.Error) and sqlite_code:
        entry["sqlite_code"] = sqlite_code
    if isinstance(error, OSError) and error.errno is not None:
        entry["os_error_code"] = error.errno
    winerror = getattr(error, "winerror", None)
    if isinstance(error, OSError) and winerror is not None:
        entry["windows_error_code"] = winerror
    if isinstance(error, RuntimeError):
        match = re.match(r"Omblepy failed \(exit (-?\d+)\):", str(error))
        if match:
            entry["worker_exit_code"] = int(match.group(1))
    path = sync_log_path(database)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry, ensure_ascii=True) + "\n")
    return path
