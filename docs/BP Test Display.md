# Omron Evolv test display

Run the commands below from the project root.

After cloning the project, initialize the included Omblepy submodule and
install its Python dependencies:

```powershell
git submodule update --init --recursive
python -m pip install -r .\requirements.txt -r .\omblepy\requirements.txt
```

Run the display with Python on Windows:

```powershell
python .\bp_test_display.py
```

The display opens on **Dashboard**. Open **Measurement History** to see saved
readings newest first. Use **Sort** to switch between newest and oldest first. Select a row to
see its raw movement and irregular-heartbeat flags.
Use the measurement range to show all readings, today, or the last 7 or 30
calendar days including today. These ranges use the computer's local date and
exclude readings dated after today; **All Readings** also shows future-dated
readings. Choose **Custom**, enter both dates in `DD/MM/YYYY` format or select
them using the calendar icons,
then select **Apply**. Both dates are inclusive, and custom ranges can include
future-dated readings. The active range stays unchanged until you apply a
valid selection. Use the scrollbars to browse the readings.

The **Dashboard** defaults to today's individual measurements, Normal Vision,
Straight Lines (Raw), and personal ranges shown when saved. If ranges are not
saved, their toggle is disabled until they are available. Select **Chart line
style** to choose:

- **Straight Lines (Raw)** (default): individual readings connected by straight lines.
- **Smoothed Trend Line**: moving averages only; individual spikes may be hidden.
- **Hybrid (Raw Dots + Smooth Line)**: individual reading dots and a moving
  average line.

Use **Chart display** to choose all individual measurements, readings assigned
to morning sessions, or readings assigned to evening sessions. Session modes
use explicit database assignments, not the measurement's time of day; they
exclude unassigned readings. The date range applies to measurement timestamps,
not the session date. Raw styles show individual assigned readings; trend
styles aggregate those readings by time bucket, not separately by session.
Use Measurement Sessions to assign or reassign readings to those sessions.

Each trend point averages the readings in its bucket and the immediately
preceding and following buckets. Every reading has equal weight, and an empty
bucket is not skipped to find a more distant neighbour. A window containing one
reading shows that reading. One day uses hourly buckets, seven days uses
calendar days, and 30 days uses consecutive seven-day buckets starting at the
beginning of the range. All Readings uses monthly buckets for the current and
preceding 11 calendar months through today. Custom ranges use hourly buckets
for one day, daily for 2-7 days, weekly for 8-30 days, and monthly for longer
ranges. The custom range includes both selected dates. The dashboard reloads
saved data when opened.

The Dashboard's **24 Hrs** period covers the current calendar day, not a
rolling 24-hour window. Both graphs show hourly labels from 00:00 to 24:00,
weekday AM/PM labels for seven days, and Day 1 through Day 30 for a 30-day
range, with Day 1 as the oldest date. AM/PM labels refer to clock time and do
not imply session assignment. Other ranges use calendar dates or month and year
labels. Labels are reduced when needed to fit the chart. Vertical axes show
their units, use rounded intervals and
expand for all displayed readings and, on the blood-pressure chart, visible
personal ranges. Axis labels do not change the trend aggregation described above.

Hover over a raw dot for its date, time and reading. In trend-only mode, hover
over a trend point for the date span, count and average of the readings in its
window. Blood pressure and hover Bpm are rounded to the nearest whole number,
with halves rounded away from zero; plotted Bpm averages retain their fractional
values. Trend curves pass through their average points and stay between adjacent
points. The curves are interpolation, not additional measurements, and may
bridge gaps without readings.

Use **Accessibility** to choose Normal Vision, Protanopia, Deuteranopia or
Tritanopia chart colours. The colour-blind options also distinguish diastolic
readings with dashed lines and square markers. Each uses three colours from
[LabCanvas's three-group palette guidance](https://www.labcanvas.com/tools/palettes/for/3-groups):
Protanopia uses its Okabe-Ito recommendation for thin lines on white,
Deuteranopia uses Paul Tol bright, and Tritanopia uses the first three
ColorBrewer Dark2 colours. These are colour-blind-friendly choices, not
simulations or guarantees of suitability for every individual.
The Dyslexia option uses a soft cream chart background, charcoal text and
axes, and light grey gridlines. The hover overlay also uses cream and
charcoal. This is an optional presentation style; individual preferences
vary. See the [British Dyslexia Association resources](https://www.bdadyslexia.org.uk/resources)
for its style guide.

Select **Measurement Statistics** on Dashboard or open the **Statistics** tab
to view the count and the averages, minimums and maximums of systolic, diastolic
and pulse readings. These descriptive statistics use the active Measurement
History date range, not the Dashboard chart filter, and reload when the tab
opens. All Readings includes all stored measurements; custom dates are inclusive.
An empty range shows dashes. Values are whole numbers, rounded to the nearest
number with halves away from zero.

Import CSV remains a placeholder.

In **Settings**, enter systolic lower and upper and diastolic lower and upper
personal range limits in mmHg, then select **Save Ranges**. All four fields
require positive whole numbers, and each lower value must be no greater than its upper
value. There are no default ranges; use values agreed with your clinician.

In **Personal details**, enter the patient's identification and contact details.
Fields marked * are required; date of birth must be a valid, non-future date in
DD/MM/YYYY format. CHI and the other health reference number are optional and
are not verified against a health service. Select **Save Details** to save;
**Cancel Details Changes** reloads saved details. Unsaved changes and edits
from another window are protected. Confirm the details are correct before using
them for patient identification. Details are stored locally in the readings
database without application-level encryption; protect that database and its
backups. A version-5 database is backed up before its upgrade.

In **General practitioner details**, save or edit the practitioner's name,
practice name, address, telephone number and practice email address. All fields are optional.
**Cancel GP Changes** reloads saved details; unsaved and conflicting edits are
protected. Before emailing a blood pressure report, check that the practice
accepts reports by email and can receive patient-identifiable information
securely. The app does not currently email reports. GP details share the same
local database and privacy considerations; a version-6 database is backed up
before upgrading.
Existing GP details are also backed up before the version-7 upgrade that adds
the practitioner name.

On **Medication Register**, add or edit patient-entered medication details:
name, optional strength, prescribed schedule, and optional start/end dates.
Archive retains the medication and its linked events; edit its status to restore
it. Changing a medication name changes the label on linked events and requires
confirmation. For a different medication, archive the old record and add a new
one. Record or edit patient-reported events as Taken, Not taken or Unsure;
the date is required, while actual time (HH:MM) and notes are optional.
Events are not independently verified. An absent entry does not establish a
missed dose or non-compliance, and no adherence estimate or dosage advice is
provided. Medication information is stored
locally without application-level encryption; protect the database and backups.

The Dashboard's **Generate GP Report** opens a patient-controlled preview.
Select the inclusive period and optional medication register, patient-reported
events (including event notes), observations, and measurement notes. The register reflects
currently saved medications, including archived entries; event and measurement
dates are filtered to the period. Session summaries use only explicitly
assigned readings within that period. Verify patient and GP details and the
entire preview before saving. Changing report options invalidates the preview;
later database changes do not change it. The PDF is descriptive and is not a
clinical assessment. Missing events do not imply non-compliance.
Report graphs show individual measurements across the full selected reporting
period. For all measurements, the axes cover the first through last measurement
dates; a one-day report uses a 24-hour time axis.

When observations are included, detailed history uses the arm icon for a
movement flag of 1 and the heart icon for an irregular-heartbeat flag of 1;
a zero is blank and unrecognized values are shown explicitly. When selected,
measurement notes appear alongside their individual readings.

Temporary previews and saved reports contain patient-identifiable information.
Close the PDF viewer before closing the report window to remove previews;
the application reports cleanup failures and their paths. A crash may leave
temporary files behind. Protect saved PDFs and use a secure practice-approved
channel for sharing; the application does not send emails. Report generation
requires Windows Arial fonts and rejects unsupported characters rather than
silently changing them.
An existing version-8 database is backed up before upgrading.
**Cancel Changes** reloads saved values. Leaving the tab or closing with
unsaved edits prompts to save, discard or continue editing. If another window
changes the ranges, saving reports a conflict and retains the unsaved entries;
use **Cancel Changes** to reload. Ranges are stored in the readings database
and the database is backed up before upgrading an existing version-3 database
to add range storage.

On the Dashboard, select **Show personal blood pressure ranges** to overlay
the saved systolic and diastolic ranges on the blood-pressure chart. The bands have
separate legend entries and boundary patterns, and the current range values
are shown beside the checkbox; they do not affect the Bpm chart. The displayed
limits are the current saved ranges applied to the
entire selected date range, not a record of earlier ranges. The checkbox is
unavailable until ranges are saved, and the dashboard reloads them when
opened. A smoothed trend can conceal individual readings outside the ranges;
choose raw or hybrid mode to see individual readings.

Select a measurement to add or edit its optional note, then choose **Save Note**.
**Cancel Changes** reloads the saved note; **Delete Note** asks for confirmation.
The application prompts before leaving unsaved changes and reports conflicting
edits from another window without discarding the text being edited. Empty notes
cannot be saved; use **Delete Note** to remove a saved note.

On Dashboard, **Manual Entry** opens an editable list of measurements. Enter
the date as DD/MM/YYYY, the time as 24-hour HH:MM or HH:MM:SS, and positive
whole-number systolic, diastolic and pulse values. Add or remove rows before
saving. If any row is invalid or its timestamp duplicates another entry or an
existing reading, no rows in that batch are saved. Closing the form prompts
before discarding unsaved changes. Manual readings are identified in history
and reports; movement and heartbeat indicators are not recorded for them.
An unsaved history note is preserved, and its history refresh is deferred
until the note is saved or cancelled.

The display uses the included `omblepy` source by default. To transfer new
readings, select **Synchronise** on Dashboard, activate the paired monitor's
normal Bluetooth transfer mode, and select **Start synchronisation**. The
progress bar advances through preparation, reading, saving and display refresh.
It shows completed stages, not transfer percentage or remaining time. Reading
the monitor may take a while without the bar moving. The window reports
success, failures, and skipped conflicts. Failures open a centred window with
guidance and optional technical details. Select **View error log** there or in
the synchronisation window to inspect recent errors. The log is stored as
`sync-errors.log` beside the readings database; it records timestamps, stages,
error types and available system codes, but not measurements or raw device
output. If the log cannot be written, the error window says so.
The Dashboard refreshes when visible or reopened. Select **Refresh** to reload
its readings and personal ranges manually without changing the current chart
settings or applied date range. Measurement History refreshes
after a successful transfer, unless a note has unsaved edits. A transfer can
also be started from **Device Transfer**.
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
python -m pip install -r .\requirements.txt -r .\omblepy\requirements.txt -r .\requirements-build.txt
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

The **Measurement Sessions** tab starts sessions for a selected date and
period. Select a session and measurements to assign them; reassignment
requires confirmation. Finish a session when ready, and resume it before
changing its assignments. To delete an in-progress or completed session,
select **Delete Selected** and confirm. Its assigned measurements become
unclassified; the measurements themselves are not deleted. The tables refresh
together and refresh again when the tab is opened. Original readings remain unchanged. Existing sessions
created before completion tracking was introduced are treated as in progress,
because their previous completion state is unknown.

Session summaries are descriptive only: they show no measurements, a single
measurement, or the average of all assigned measurements. Blood pressure and
pulse averages use whole-number rounding (halves away from zero), matching the
Dashboard. Movement and irregular-heartbeat flags do not automatically exclude
readings. Concurrent session or assignment changes require a refresh before
retrying; changes to a selection are applied together or not at all.

The existing readings database is migrated transactionally. Before upgrading
an older database, the application saves a verified backup alongside it:
`readings.pre-sessions-<id>.sqlite3` for the original schema or
`readings.pre-reading-id-<id>.sqlite3` when adding reading IDs, or
`readings.pre-notes-<id>.sqlite3` when adding notes,
`readings.pre-targets-<id>.sqlite3` when adding personal ranges, or
`readings.pre-session-lifecycle-<id>.sqlite3` when adding session status, or
`readings.pre-manual-readings-<id>.sqlite3` when adding manual-entry provenance
to a version-9 database.
Both the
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
- [bp_app/session_view.py](../bp_app/session_view.py): measurement session interface.
- [bp_app/service.py](../bp_app/service.py): transfer-to-archive workflow.
- [bp_app/readings.py](../bp_app/readings.py): shared reading fields and normalization.
- [bp_omblepy_worker.py](../bp_omblepy_worker.py): isolated worker used in bundled builds.
- [MeaTabularBP.spec](../MeaTabularBP.spec): standalone build configuration.
