# MeaTabularBP

MeaTabularBP is a work-in-progress personal blood pressure application. It
imports readings from a paired Omron Evolv using
[Omblepy](https://github.com/felthamn136/omblepy) and stores them locally in
SQLite. Development and Bluetooth testing are on Windows; Linux support is
planned but untested.

## Features

- Transfer monitor readings, import CSV files or enter measurements manually.
  Existing readings are never overwritten; conflicting timestamps are reported.
- Review measurement history, notes, charts and descriptive statistics, with
  optional accessibility and dark-mode settings.
- Assign readings to morning or evening sessions, optionally group new Bluetooth
  readings using wake-based tracking days, and review sessions or a home
  monitoring assessment.
- Save personal ranges, patient and GP details, and a patient-reported
  medication register.
- Preview and save GP reports with the combined Dashboard chart and optional
  informational Statistics snapshot, and browse the user guide offline.

Device indicators and assessments are not diagnoses, and medication records
are patient-reported. Check readings and reports and consult a clinician when
needed. See the [detailed guide](<docs/BP Test Display.md>) for instructions,
limitations and interpretation.

## Windows test installer

The unsigned per-user test installer includes Python, SQLite, Omblepy and its
dependencies. Windows may show an unsigned-publisher warning. One real
monitor reading has been transferred successfully, but installation on a
separate clean Windows machine still needs testing.

A first packaged beta starts with an empty, separate database, even if an
earlier version has data. Existing data is not deleted or imported.
Reinstallation or upgrade preserves beta readings. Close all copies of the app
before setup and do not reopen them until it finishes. If a beta database is found, setup
creates a checked `readings.pre-installer-*.sqlite3` backup alongside it;
setup stops if the backup fails. Setup does not create, migrate or delete the
readings database. Uninstall leaves the database, backups, settings and transfer
files in place.

For build instructions, see
[Build the Windows test installer](<docs/BP Test Display.md#build-the-windows-test-installer>).

## Versioning

The project uses `MAJOR.MINOR.PATCH` versions: increase MAJOR for incompatible
changes, MINOR for backwards-compatible features, and PATCH for fixes. While
the application is still pre-1.0, a MINOR increase may also include
incompatible changes; describe those clearly in the release notes.

Pre-releases use a suffix such as `0.2.0-beta.1`; increment the final number
for subsequent betas of the same version. The existing `v0.1.0-beta` tag
predates this numbering convention. The current development target is
`0.2.0-beta.1`, not a released version.

The application version is defined in
[bp_app/assets/app_version.txt](bp_app/assets/app_version.txt). The About tab
displays it, and the installer reads the version from the built application
payload for its metadata and filename. Each application build regenerates its
bundled offline guide with that version. Update the file before rebuilding for
a release, document
notable changes and compatibility considerations, and tag
the release commit with the same version prefixed by `v` (for example,
`v0.2.0-beta.1`). Development builds made from uncommitted changes or commits
after a release tag are not the tagged release, even if they share its version.
Database schema versions are separate from application versions.

## Run from source on Windows

Install Python with Tkinter, then initialize the Omblepy submodule and install
the dependencies:

```powershell
git submodule update --init --recursive
python -m pip install -r .\requirements.txt -r .\omblepy\requirements.txt
python .\bp_test_display.py
```

In **Device Setup**, select the model, put the already-paired monitor into
transfer mode, and find or enter its address. Confirm the device yourself:
Bluetooth names do not prove its model. The app imports user 1, does not pair
devices or change monitor settings, and has only been tested with the Evolv.
For subsequent transfers, put the monitor into transfer mode and select
**Synchronise** on the Dashboard.

## Data, privacy and backups

- Packaged beta database: `%USERPROFILE%\MeaTabula-Beta\SQLite_UserDate\readings.sqlite3`.
  Running from source uses `%USERPROFILE%\SQLite_UserDate\readings.sqlite3`
  on Windows (`~/SQLite_UserDate/readings.sqlite3` on Linux).
- Packaged beta transfer files: `%LOCALAPPDATA%\MeaTabularBP-Beta\readings\tests`
  on Windows. Source runs use `%LOCALAPPDATA%\MeaTabularBP\readings\tests`.
- The database, backups, transfer files and exported reports contain health
  data without application-level encryption. The app provides no database
  password. Protect your Windows account, use device encryption or BitLocker
  where available, and protect external backups separately. Disk encryption
  does not protect files from someone using your signed-in account.

Use **Settings > Back up database...** regularly and keep a protected copy on
separate storage. A backup contains only data saved when it was made. For safe
restoration, including preserving the existing database and its associated
files, follow [Backup and restore](<docs/BP Test Display.md#backup-and-restore>).
If a previously initialized database is missing, the app reports it rather
than silently replacing it; this protection cannot detect loss of both markers.

## Tests

```powershell
python -m unittest discover -s tests -v
```

Transfer tests use simulated readings and do not require a monitor.

## Project layout

- `bp_app/`: application, device and database modules.
- `tests/`: automated tests.
- `docs/`: detailed usage, database and build documentation.
- `omblepy/`: Omblepy Git submodule.
- `dist/`: generated builds, excluded from Git.
