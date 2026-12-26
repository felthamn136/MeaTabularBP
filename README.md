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
- Preview and save GP reports with daily-average charts and browse the user
  guide offline.

Device indicators and assessments are not diagnoses, and medication records
are patient-reported. Check readings and reports and consult a clinician when
needed. See the [detailed guide](<docs/BP Test Display.md>) for instructions,
limitations and interpretation.

## Windows test installer

The unsigned per-user test installer includes Python, SQLite, Omblepy and its
dependencies. Windows may show an unsigned-publisher warning. One real
monitor reading has been transferred successfully, but installation on a
separate clean Windows machine still needs testing.

A new Windows profile starts with an empty database. Reinstallation or upgrade
preserves existing readings. Close all copies of the app before setup and do
not reopen them until it finishes. If an existing database is found, setup
creates a checked `readings.pre-installer-*.sqlite3` backup alongside it;
setup stops if the backup fails. Setup does not create, migrate or delete the
readings database. Uninstall leaves the database, backups, settings and transfer
files in place.

For build instructions, see
[Build the Windows test installer](<docs/BP Test Display.md#build-the-windows-test-installer>).

## Run from source on Windows

Install Python with Tkinter, then initialize the Omblepy submodule and install
the dependencies:

```powershell
git submodule update --init --recursive
python -m pip install -r .\requirements.txt -r .\omblepy\requirements.txt
python .\bp_test_display.py
```

In **Device Settings**, select the model, put the already-paired monitor into
transfer mode, and find or enter its address. Confirm the device yourself:
Bluetooth names do not prove its model. The app imports user 1, does not pair
devices or change monitor settings, and has only been tested with the Evolv.
For subsequent transfers, put the monitor into transfer mode and select
**Synchronise** on the Dashboard.

## Data, privacy and backups

- Database: `%USERPROFILE%\SQLite_UserDate\readings.sqlite3` on Windows
  (`~/SQLite_UserDate/readings.sqlite3` on Linux).
- Transfer CSV files: `%LOCALAPPDATA%\MeaTabularBP\readings\tests` on Windows.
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
