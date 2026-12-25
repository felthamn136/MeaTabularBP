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
readings. Choose **Custom**, enter both dates in `DD/MM/YYYY` format or select
them using the calendar icons,
then select **Apply**. Both dates are inclusive, and custom ranges can include
future-dated readings. The active range stays unchanged until you apply a
valid selection. Use the scrollbars to browse the readings. Other planned tabs
are not active yet.

Select a measurement to add or edit its optional note, then choose **Save Note**.
**Cancel Changes** reloads the saved note; **Delete Note** asks for confirmation.
The application prompts before leaving unsaved changes and reports conflicting
edits from another window without discarding the text being edited. Empty notes
cannot be saved; use **Delete Note** to remove a saved note.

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
Each reading has a permanent numeric `reading_id` primary key. The timestamp
remains unique for import matching, as in Omblepy's CSV merge.
Transfers add new timestamps without changing saved readings. If a timestamp
already exists with different values, it is skipped and reported as a
conflict; the existing values remain unchanged. This means multiple readings
with the same timestamp are not yet supported. The database is for one monitor/user.

Each test also saves Omblepy's CSV and any backups in a separate folder under
`%LOCALAPPDATA%\MeaTabularBP\readings\tests`. Previous saved files are not
deleted. A transfer reads the monitor's stored measurements, including older
ones. The database and CSV files contain health data in plain text.
The history table shows "Movement detected" or "Irregular heartbeat noted"
when the corresponding device flag is 1, and leaves the cell blank when it is 0.
Other values are shown as unrecognized flags. Select a reading to see its raw
flags. These indicators report device flags, not a medical diagnosis.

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
an older database, the application saves a verified backup alongside it:
`readings.pre-sessions-<id>.sqlite3` for the original schema or
`readings.pre-reading-id-<id>.sqlite3` when adding reading IDs, or
`readings.pre-notes-<id>.sqlite3` when adding notes. Both the
database and backups contain health data. Unknown or newer database versions
are rejected, so older application builds cannot open an upgraded database.

Notes are stored separately and linked to readings by `reading_id`. A note
cannot be orphaned, and a reading with a note or note-audit history cannot be
deleted without explicitly addressing those records. Each successful note
creation, update or deletion writes an audit event in the same transaction.
The audit stores the reading ID, action and UTC time, but not note text or a
user identity. Audit entries cannot be edited or deleted through the normal
schema, but someone with full access to the SQLite file can alter the database
or its protections; the audit is not tamper-proof and is not a backup.
SQLite clients accessing the database directly must enable foreign keys.
Notes and existing backups can contain private text in plain text; deleting a
note does not guarantee its secure erasure from files or backups.

On the first run after changing the SQLite folder, if the destination database
does not exist, the application copies the previous database and
schema-migration backups into `SQLite_UserDate` without overwriting existing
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
- [bp_app/date_picker.py](../bp_app/date_picker.py): the reusable calendar picker.
- [bp_app/omblepy_adapter.py](../bp_app/omblepy_adapter.py): Omblepy invocation and CSV reading.
- [bp_app/storage.py](../bp_app/storage.py): SQLite archive and duplicate handling.
- [bp_app/schema.py](../bp_app/schema.py): database versioning and migration.
- [bp_app/notes.py](../bp_app/notes.py): note persistence and conflict detection.
- [bp_app/paths.py](../bp_app/paths.py): user data paths and SQLite relocation.
- [bp_app/sessions.py](../bp_app/sessions.py): explicit session assignment and summaries.
- [bp_app/service.py](../bp_app/service.py): transfer-to-archive workflow.
- [bp_app/readings.py](../bp_app/readings.py): shared reading fields and normalization.
- [bp_omblepy_worker.py](../bp_omblepy_worker.py): isolated worker used in bundled builds.
- [MeaTabularBP.spec](../MeaTabularBP.spec): standalone build configuration.
