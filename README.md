# MeaTabularBP

MeaTabularBP is a work-in-progress personal blood pressure application. It
imports readings from a paired Omron Evolv using
[Omblepy](https://github.com/felthamn136/omblepy) and stores them locally in
SQLite.

Development and Bluetooth testing are currently on Windows. Linux support is
planned but has not yet been tested.

## Current features

- View saved measurements newest or oldest first, including movement and
  heartbeat indicators and the device's raw flags in the selected details.
- Filter history by today, the last 7 or 30 calendar days, all readings, or
  an inclusive custom date range entered manually or selected with calendars.
- Transfer readings from an already-paired monitor. Existing readings are
  never overwritten; conflicting timestamps are reported.
- Give each reading a persistent numeric ID; timestamps remain unique for
  the current import duplicate check.
- Add, edit or delete one optional note per reading, with a metadata-only
  audit trail and protection against conflicting edits.
- Store morning and evening sessions and their reading assignments in the
  database. The session-management interface is not yet implemented.

## Run from source on Windows

Install Python with Tkinter, then initialize the Omblepy submodule and install
its dependencies:

```powershell
git submodule update --init --recursive
python -m pip install -r .\omblepy\requirements.txt
python .\bp_test_display.py
```

The application opens on **Measurement History**. To import readings, open
**Device Transfer**, put the paired monitor into Bluetooth transfer mode, and
select **Device ready - start transfer**.

## Data and privacy

The database is stored at
`%USERPROFILE%\SQLite_UserDate\readings.sqlite3` on Windows. On Linux, the
intended location is `~/SQLite_UserDate/readings.sqlite3`. Database backups
are stored alongside the database. Omblepy's transfer CSV files are kept
separately under `%LOCALAPPDATA%\MeaTabularBP\readings\tests` on Windows.

These files contain health data in plain text. Protect and back them up
appropriately.

## Tests

Run the application and database tests with:

```powershell
python -m unittest discover -s tests -v
```

The transfer tests use simulated readings; a monitor is not needed to run the
test suite.

## Project layout

- `bp_app/`: application, device and database modules.
- `tests/`: automated regression tests.
- `docs/`: detailed setup and build documentation.
- `omblepy/`: the Omblepy Git submodule.
- `dist/`: generated standalone builds, excluded from Git.

The VS Code workspace settings exclude generated `dist/` and `build/`
folders from Pylance analysis; the builds remain available to run.

For detailed setup, database migration, application structure, and standalone
Windows build instructions, see [BP Test Display.md](<docs/BP Test Display.md>).
