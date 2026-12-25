"""Temporary report previews with crash-recoverable, per-dialog leases."""

import re
import sqlite3
import stat
import uuid


LEASE_ID = 0x4D505631
DIRECTORY_NAME = re.compile(r"preview-[0-9a-f]{32}\Z")
PDF_NAME = re.compile(r"report-[0-9a-f]{32}\.pdf\Z")


def preview_root(database):
    return database.parent / ".report-previews"


def _is_reparse_point(path):
    attributes = getattr(path.lstat(), "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _remove_previews(directory):
    failures = []
    for path in directory.iterdir():
        if PDF_NAME.fullmatch(path.name):
            try:
                if path.is_symlink() or _is_reparse_point(path) or not path.is_file():
                    raise OSError("Preview is not a regular file.")
                path.unlink()
            except OSError as exc:
                failures.append(f"{path}: {exc}")
        elif path.name not in ("lease.sqlite3", "lease.sqlite3-journal", "ready"):
            failures.append(f"{path}: unexpected file was not removed")
    return failures


def _remove_lease_files(directory):
    failures = []
    for name in ("ready", "lease.sqlite3-journal", "lease.sqlite3"):
        path = directory / name
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            failures.append(f"{path}: {exc}")
    if not failures:
        try:
            directory.rmdir()
        except FileNotFoundError:
            pass
        except OSError as exc:
            failures.append(f"{directory}: {exc}")
    return failures


class PreviewLease:
    def __init__(self, database):
        root = preview_root(database)
        root.mkdir(parents=True, exist_ok=True)
        if root.is_symlink() or _is_reparse_point(root) or not root.is_dir():
            raise OSError(f"Preview location is not a regular directory: {root}")
        self.directory = root / f"preview-{uuid.uuid4().hex}"
        self.directory.mkdir(mode=0o700)
        self.connection = None
        try:
            self.connection = sqlite3.connect(self.directory / "lease.sqlite3", timeout=0)
            self.connection.execute(f"PRAGMA application_id = {LEASE_ID}")
            self.connection.execute("BEGIN EXCLUSIVE")
            with (self.directory / "ready").open("xb"):
                pass
        except (OSError, sqlite3.Error) as exc:
            if self.connection is not None:
                self.connection.close()
            failures = _remove_lease_files(self.directory)
            if failures:
                raise OSError("Could not clean up preview lease: " + "; ".join(failures)) from exc
            raise

    def create(self):
        path = self.directory / f"report-{uuid.uuid4().hex}.pdf"
        with path.open("xb"):
            pass
        return path

    def close(self):
        failures = _remove_previews(self.directory)
        if failures:
            return failures
        self.connection.close()
        return _remove_lease_files(self.directory)


def cleanup_abandoned_previews(database):
    root = preview_root(database)
    if not root.exists():
        return []
    if not root.is_dir() or root.is_symlink() or _is_reparse_point(root):
        raise OSError(f"Preview location is not a regular directory: {root}")
    failures = []
    for directory in root.iterdir():
        if not DIRECTORY_NAME.fullmatch(directory.name):
            continue
        try:
            if directory.is_symlink() or _is_reparse_point(directory) or not directory.is_dir():
                failures.append(f"{directory}: preview location is not a regular directory")
                continue
            lease = directory / "lease.sqlite3"
            ready = directory / "ready"
            if (not ready.is_file() or ready.is_symlink() or _is_reparse_point(ready)
                    or not lease.is_file() or lease.is_symlink() or _is_reparse_point(lease)):
                if any(PDF_NAME.fullmatch(path.name) for path in directory.iterdir()):
                    failures.append(f"{directory}: preview lease is incomplete; files were not removed")
                continue
        except FileNotFoundError:
            continue
        connection = None
        try:
            connection = sqlite3.connect(lease.resolve().as_uri() + "?mode=rw", uri=True, timeout=0)
            connection.execute("BEGIN EXCLUSIVE")
            if connection.execute("PRAGMA application_id").fetchone()[0] != LEASE_ID:
                raise sqlite3.DatabaseError("Unrecognized preview lease.")
            problems = _remove_previews(directory)
            if problems:
                failures.extend(problems)
                continue
        except sqlite3.OperationalError as exc:
            code = getattr(exc, "sqlite_errorcode", None)
            if directory.exists() and (code is None or code & 0xFF not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)):
                failures.append(f"{directory}: {exc}")
            continue
        except FileNotFoundError:
            continue
        except (OSError, sqlite3.Error) as exc:
            failures.append(f"{directory}: {exc}")
            continue
        finally:
            if connection is not None:
                connection.close()
        failures.extend(_remove_lease_files(directory))
    return failures
