# Omron Evolv test display

Run the commands below from the project root.

After cloning the project, initialize the included Omblepy submodule and
install its Python dependencies:

```powershell
git submodule update --init --recursive
python -m pip install -r .\omblepy\requirements.txt
```

Run the display with Python on Windows:

```powershell
python .\bp_test_display.py
```

The display opens on **Measurement History**, showing saved readings newest
first. Use **Sort** to switch between newest and oldest first. Select a row to
see its raw movement and irregular-heartbeat flags.
Use the measurement range to show all readings, today, or the last 7 or 30
calendar days including today. These ranges use the computer's local date and
exclude readings dated after today; **All Readings** also shows future-dated
readings. Choosing **Custom** leaves the current selection unchanged until
custom dates are implemented. Navigation buttons, notes and other
planned tabs are not active yet; use the scrollbar to browse the readings.

The display uses the included `omblepy` source by default. To transfer new
readings, open **Device Transfer**, activate the monitor's normal Bluetooth
transfer mode, then select **Device ready - start transfer**. New readings
appear in Measurement History.
The monitor must already be paired. The display uses the Bluetooth address in
`device details.md`, which can be changed in the window.

Omblepy is included as a Git submodule from
[felthamn136/omblepy](https://github.com/felthamn136/omblepy). A different
Omblepy source folder can also be supplied at startup:

```powershell
python .\bp_test_display.py --omblepy "C:\path\to\omblepy"
```

## Build a standalone Windows folder

With the Omblepy submodule initialized, install the runtime and build
dependencies, then build:

```powershell
python -m pip install -r .\omblepy\requirements.txt -r .\requirements-build.txt
python -m PyInstaller .\MeaTabularBP.spec
```

Run `dist\MeaTabularBP\MeaTabularBP.exe`. Distribute the entire
`dist\MeaTabularBP` folder: it includes the Python runtime, SQLite, the Omblepy
worker, and its device drivers. A separate Python installation or SQLite
server is not needed on the target Windows computer. This produces a portable
folder, not an installer.

PyInstaller builds for the operating system on which it runs. A Linux build
must be made and tested on Linux; Linux packaging and Bluetooth transfer have
not yet been verified.

Readings are stored in `%USERPROFILE%\SQLite_UserDate\readings.sqlite3`
on Windows (`~/SQLite_UserDate/readings.sqlite3` on Linux).
The measurement timestamp identifies a reading, as in Omblepy's CSV merge.
Transfers add new timestamps without changing saved readings. If a timestamp
already exists with different values, it is skipped and reported as a
conflict; the existing values remain unchanged. The database is for one
monitor/user.

Each test also saves Omblepy's CSV and any backups in a separate folder under
`%LOCALAPPDATA%\MeaTabularBP\readings\tests`. Previous saved files are not
deleted. A transfer reads the monitor's stored measurements, including older
ones. The database and CSV files contain health data in plain text.
The movement and irregular-heartbeat columns show the device's raw flags, not
a medical interpretation.

## Session database

The database supports morning and evening sessions, with zero or more
explicitly assigned readings. More than one session may be recorded on the
same day. Existing and newly imported readings remain unassigned until
selected; a reading can belong to at most one session.

Session summaries expose the reading count, exact systolic/diastolic/pulse
sums and an `empty`, `single` or `average` label. A display can derive an
average from the sums and count; a whole-number rounding rule has not yet been
chosen. All assigned readings contribute; movement and irregular-heartbeat
flags do not automatically exclude readings. Assignments can be corrected
without deleting the original reading. There is not yet a session-management
interface in the test display.

The existing readings database is migrated transactionally. Before upgrading
an older database, the application saves a verified
`readings.pre-sessions-<id>.sqlite3` backup alongside it. Both files contain
health data. Unknown or newer database versions are rejected.

On the first run after changing the SQLite folder, if the destination database
does not exist, the application copies the previous database and
session-migration backups into `SQLite_UserDate` without overwriting existing
files. The original copies are retained at
`%LOCALAPPDATA%\MeaTabularBP\readings` on Windows or
`~/.mea-tabular-bp/readings` on Linux. Use the updated application after
relocation: older versions continue to use the old database and their new
readings will not automatically appear in the relocated database.
If the application reports an interrupted relocation, do not delete the
database or relocation lock; keep the original files and seek help to recover.

## Application structure

- [bp_test_display.py](../bp_test_display.py): application entry point and paths.
- [bp_app/display.py](../bp_app/display.py): the Tkinter user interface.
- [bp_app/omblepy_adapter.py](../bp_app/omblepy_adapter.py): Omblepy invocation and CSV reading.
- [bp_app/storage.py](../bp_app/storage.py): SQLite archive and duplicate handling.
- [bp_app/schema.py](../bp_app/schema.py): database versioning and migration.
- [bp_app/paths.py](../bp_app/paths.py): user data paths and SQLite relocation.
- [bp_app/sessions.py](../bp_app/sessions.py): explicit session assignment and summaries.
- [bp_app/service.py](../bp_app/service.py): transfer-to-archive workflow.
- [bp_app/readings.py](../bp_app/readings.py): shared reading fields and normalization.
- [bp_omblepy_worker.py](../bp_omblepy_worker.py): isolated worker used in bundled builds.
- [MeaTabularBP.spec](../MeaTabularBP.spec): standalone build configuration.
