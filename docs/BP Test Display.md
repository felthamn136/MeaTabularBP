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

The display opens on **Dashboard**. Select the question-mark Help button to open the bundled guide
offline in a separate window that can remain open alongside the application.
The section selector and arrow buttons navigate its original pages. Enter a
word or phrase and select the magnifying glass to find the next matching page;
the refresh icon reloads the guide. Hover over or focus an icon to see its
label. Pages automatically fit the Help window and resize with it. Select
**Larger page** to zoom in. Use the mouse wheel to move vertically and
Shift+mouse wheel to move horizontally. You can also focus the page and use
the arrow keys or Page Up and Page Down.

Application dialogs follow the selected appearance and open centred on the
main window; date picker calendars open beside their calendar buttons, moving
above them when needed to fit on screen. Help remains a separate window.
Operating-system file pickers and message boxes use the system's
appearance and window positioning.

**About** displays the application version, purpose and development credit.
Application versions use `MAJOR.MINOR.PATCH`, with a `beta` suffix for
pre-releases; see the [versioning convention](../README.md#versioning).

Open **Measurement History** to see saved
readings newest first. Use **Sort** to switch between newest and oldest first. Select a row to
see its raw movement and irregular-heartbeat flags.
Use the measurement range to show all readings, today, or the last 7 or 30
calendar days including today. These ranges use the computer's local date and
exclude readings dated after today; **All Readings** also shows future-dated
readings. Choose **Custom** to show the date fields, enter both dates in
`DD/MM/YYYY` format or select them using the calendar icons,
then select **Apply**. Both dates are inclusive, and custom ranges can include
future-dated readings. The active range stays unchanged until you apply a
valid selection. Use the scrollbars to browse the readings.

The **Dashboard** defaults to the last seven calendar days, daily averages,
Normal Vision, and personal ranges shown when saved. The
combined chart pairs systolic and diastolic markers on the left-hand mmHg axis;
the dashed pulse line uses the right-hand bpm axis. The two shaded bands show
the saved systolic and diastolic ranges, not pulse ranges. If ranges are not
saved, their toggle is disabled until they are available.

With **Daily averages** selected, each day's point averages all included
readings equally. Days without readings have no point, and the lines do not
bridge those gaps. Hover over a marker to see the date, number of readings and
average values. Clear **Daily averages** to show individual readings; the
**30 Days** preset still uses daily-average dots as before.

Use **Chart display** to choose all individual measurements, readings assigned
to morning sessions, or readings assigned to evening sessions. Session modes
use explicit database assignments, not the measurement's time of day; they
exclude unassigned readings. The date range applies to measurement timestamps,
not the session date. With **Daily averages** cleared, outside the 30 Days
preset the chart shows individual assigned readings.
Use Measurement Sessions to assign or reassign readings to those sessions.
For longer periods, select **Custom** and apply a date range; both dates
are included.
The dashboard reloads saved data when opened.

The Dashboard's **24 Hrs** period covers the current calendar day, not a
rolling 24-hour window. The horizontal axis shows times, calendar dates or
months as appropriate, with labels reduced when needed to fit. For daily
averages over up to seven days, labels also identify empty days and reading
counts when space permits. The two vertical axes use rounded intervals and
expand for all displayed readings and, for blood pressure, visible personal
ranges.

With daily averages cleared, outside the 30 Days preset hover over a raw dot for
its date, time and reading. Blood pressure and hover Bpm are rounded to the
nearest whole number, with halves rounded away from zero; plotted Bpm averages
retain their fractional values. In individual-reading mode the pulse line may
bridge gaps without readings.

Use **Accessibility** to choose Normal Vision, Protanopia, Deuteranopia or
Tritanopia chart colours. The colour-blind options also distinguish diastolic
readings with square markers. Each uses three colours from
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
number with halves away from zero. The snapshot plots up to the four most
recent individual readings in that range, in chronological order. Point numbers
match the adjacent table; overlapping readings may share a point. The coloured
areas reproduce the four blocks of the [Blood Pressure UK adult chart](https://www.bloodpressureuk.org/your-blood-pressure/understanding-your-blood-pressure/what-do-the-numbers-mean/):
red starts at systolic 140 or diastolic 90, yellow at systolic 120 or
diastolic 80, and the purple block covers readings with both systolic below 90
and diastolic below 60. The remaining area is green. The axes use the chart's
40–100 diastolic and 70–190 systolic scale, expanding for outlying readings.

**The chart colours alone do not identify every potentially low reading:** a
reading with either number low may appear outside the purple block. The adjacent
table uses the following general adult guide, not personal ranges in Settings,
and considers either number:

- **Low**: systolic below 90 or diastolic below 60 mmHg.
- **Reference**: systolic 90 to below 120 and diastolic 60 to below 80 mmHg.
- **Above ref.**: systolic at least 120 or diastolic at least 80, but neither
  reaches the home high threshold.
- **Home high**: systolic at least 135 or diastolic at least 85 mmHg.
- **Mixed**: one value is low and the other is raised; the table distinguishes
  **Low+raised** from **Low+high** when the home high threshold is reached.
  **Check** indicates non-positive pressure values or systolic not greater than
  diastolic.

The table uses the [NHS home-reading threshold](https://www.nhs.uk/conditions/high-blood-pressure/)
of 135/85 mmHg, so **Home high** can appear in the yellow chart area.
One reading is not a diagnosis. Individual circumstances and clinician-agreed
advice take priority; seek medical advice for concerns or symptoms.

**Import CSV** opens a mapping and preview dialog for comma-separated UTF-8
CSV files with a header row. Select a date format (DD/MM/YYYY, MM/DD/YYYY or
YYYY-MM-DD) and map the date/date-time, systolic, diastolic and pulse columns.
Time may be part of the date column or mapped separately; it must include hours
and minutes and may use seconds or AM/PM. Movement and heartbeat flag columns
and measurement notes are optional; flags must be 0, 1 or blank. Blank or
unmapped flags are shown as not recorded, not as negative results.

Preview validates all rows before saving, showing the CSV line number and
whether each measurement is new, a duplicate or a conflict. An invalid row
blocks the batch. Importing requires confirmation and saves only new
measurements in one transaction. Duplicate or conflicting timestamps are
skipped without changing existing readings or notes, including if another
window changes the database after preview. Only mapped columns are imported.
Imported measurements appear in history, charts, statistics and GP reports.

Use **Dark mode** in Settings to switch application controls and in-app
dialogs between dark and light. The preference is saved in `appearance.json`
beside the readings database. Charts retain the selected accessibility colours
and PDF reports are unchanged. Native operating-system dialogs use the system
appearance.

In **Settings**, scroll down to reach all sections when the window is smaller.
Enter systolic lower and upper and diastolic lower and upper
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
Select the inclusive period and optional Statistics snapshot, medication register,
patient-reported events (including event notes), observations, and measurement notes. The register reflects
currently saved medications, including archived entries; event and measurement
dates are filtered to the period. Session summaries use only explicitly
assigned readings within that period. Verify patient and GP details and the
entire preview before saving. Changing report options invalidates the preview;
later database changes do not change it. The PDF is descriptive and is not a
clinical assessment. Missing events do not imply non-compliance.

For guided timing, select **Prompted BP Protocol** on
Dashboard and press Start. The stopwatch prompts for the first reading at five
minutes, pauses for one minute, then runs for three more minutes before prompting
for the second reading and stopping. Reset starts the process over. The app
cannot detect actual readings: ensure they are at least one minute apart. The
popup summarises NICE guidance; this specific timer sequence is a prompting aid,
not a NICE requirement. The timer does not save readings.
Tick **Pink noise** to loop a local WAV file during the running phases. It stops
during the one-minute pause and when the timer finishes, resets or closes. The
recording is included in the application; if unavailable, choose a local WAV.
Use the computer's audio controls to adjust the volume. [AudioCheck](https://www.audiocheck.net/)
states that its tests are for personal and educational use; commercial use
requires permission.

For a separate optional **Home Monitoring Assessment**, select a monitoring
start date (day 1) and end date, load readings and explicitly confirm the
readings belonging to that period. Confirmed day-one readings remain visible
but are excluded from this assessment's average; unselected readings are not
used. The screen identifies reading dispositions and flags absent confirmed
days or sessions, unassigned or date-mismatched sessions, and consecutive
readings less than one minute apart in an assigned session. Automatic sessions
use their wake-based tracking day, including after-midnight readings; other
readings use their calendar date. Session labels may be automatic or
patient-selected. The app cannot verify seated position, waking
hours, device accuracy or device flags for this assessment. The result is not a
diagnosis or a claim of NICE compliance; review it with a clinician.

The assessment is held in memory and does not alter readings or assignments.
Open the GP report from the assessment screen to optionally include the
reviewed average, reading list and warnings separately from ordinary statistics.
The list includes all loaded readings, including those not selected. The report
period must contain the entire assessment period, including day 1, and the
calendar dates of all loaded overnight assessment readings. Extend the report
period by a day if an overnight reading falls after the assessment end date.
If readings or sessions change before preview, reload and review the assessment.
Closing the assessment discards its selection; a saved PDF remains a snapshot.
Save valid personal blood-pressure ranges in Settings before generating a
report. Reports cover at
most one year; select 24 Hrs (today), 7 days, 30 days or an
inclusive custom period. A landscape page shows the Dashboard's combined blood
pressure and pulse chart using the report period and the Dashboard's display
filter, accessibility palette, daily-average setting and personal-range
visibility. The 30-day preset always shows daily averages. Other pages remain
portrait.

For daily averages, each point averages all included readings
from one measurement calendar date, with each reading weighted equally. Points
are positioned at noon to identify the day, not the measurement time. These
are not session averages or assessment averages: day 1 remains included, and
tracking-day boundaries do not change the calendar date used here. Days without
readings have no point. The chart display filter does not change the report
summary or detailed history. The optional Statistics snapshot uses the latest
four individual readings in the report period, regardless of the Dashboard
session filter. It includes the chart, reading table and explanatory thresholds
as an informational visual guide, not a diagnosis. The existing measurement
summary remains in every report.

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
opened. A daily average can conceal individual readings outside the ranges.
To see individual readings, clear **Daily averages** and choose a period other
than 30 Days, or consult Measurement History.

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

The display uses the included `omblepy` source by default. On **Device
Settings**, choose the monitor model, put the paired device in Bluetooth
transfer mode, and select **Find nearby devices**. Choose your monitor by name
and address, or enter its Bluetooth address manually, then select **Connect
and save device**. A nearby name does not prove a monitor's model; confirm the
selected device yourself. This app does not pair monitors or change their
settings. It imports user 1 readings into the current person's database.
Only the Evolv has been tested in this app; the other listed models have basic
readout support in Omblepy but require app-level hardware testing.

After a successful transfer, the selected model, address and advertised name
are saved in `device.json` alongside the database, separately from readings.
**Forget saved device** removes those details. For later transfers, select
**Synchronise** on Dashboard, activate the paired monitor's normal Bluetooth
transfer mode, and select **Start synchronisation**. The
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
also be started from **Device Setup**. The monitor must already be paired.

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

The application window uses `bp_app\assets\mea_tabula_application_icon.png`;
the executable and installer use the matching multi-resolution
`bp_app\assets\mea_tabula_application_icon.ico`. If the PNG changes, regenerate
the ICO before rebuilding:

```powershell
python -c "from PIL import Image; Image.open(r'bp_app\assets\mea_tabula_application_icon.png').convert('RGBA').save(r'bp_app\assets\mea_tabula_application_icon.ico', sizes=[(n,n) for n in (16,20,24,32,40,48,64,128,256)])"
```

Every build from `MeaTabularBP.spec` regenerates its bundled Help PDF, page
images and search index using the version in `bp_app\assets\app_version.txt`.
Build dependencies include PyMuPDF; generation failures stop the build.

The original guide is retained in `user_guides`; editable replacement pages
are in `user_guides\help_updates.md`. To refresh the separate current PDF and
the Help asset used when running from source, run:

```powershell
python .\tools\update_user_guide.py ".\user_guides\Mea_Tabula_User_Guide_Sections_1-15_Updated.pdf" .\user_guides\help_updates.md .\user_guides\Mea_Tabula_User_Guide_Current.pdf
python .\tools\build_help.py .\user_guides\Mea_Tabula_User_Guide_Current.pdf .\bp_app\assets\user_guide.zip
```

Refresh these source copies after updating the version or guide content.
The generation tools are not needed to run Help.

PyInstaller builds for the operating system on which it runs. A Linux build
must be made and tested on Linux; Linux packaging and Bluetooth transfer have
not yet been verified.

## Build the Windows test installer

On 64-bit Windows, install Inno Setup 6 and the Python build dependencies above.
From the repository root, build the portable folder and backup helper, then
compile the installer:

The installer reads its version and filename from the built application's bundled
`app_version.txt`, which is also displayed on the About tab. Rebuild the
application after changing the [version file](../bp_app/assets/app_version.txt);
see the [versioning convention](../README.md#versioning). If overriding
`BuildDir`, supply an absolute path to the application build folder.

```powershell
python -m PyInstaller .\MeaTabularBP.spec
python -m PyInstaller --onefile --name MeaTabulaBackup --paths . --distpath .\dist\installer-tools --workpath .\build\installer-backup --specpath .\build .\tools\installer_backup.py
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" .\installer\MeaTabula.iss
```

Use the actual path to `ISCC.exe` if installed elsewhere. The resulting
`dist\installer\MeaTabula-Beta-Setup-<version>.exe` is an unsigned test installer, not a
production release. The target needs 64-bit Windows 10 or later and working
Bluetooth support for monitor transfer; it does not need a separate Python,
SQLite or Omblepy installation.

The packaged beta uses its own database and transfer folder, separate from
source runs and earlier installations. On first launch it creates an empty
database; it does not import or delete earlier data. Reinstalling or upgrading
preserves beta data, rather than resetting it. The installer excludes
SQLite/database files, CSV files and known application data JSON files from
the application payload. Build from a clean output folder and review the
release contents for personal data before distributing: filename exclusions
cannot identify data hidden under other names or inside archives.

Close all copies of the app before setup and do not reopen them until setup
finishes. Setup backs up an existing beta database before installing files.
It verifies the SQLite
integrity, foreign keys and recognized readings table and aborts if backup
fails. Backups are stored alongside the source as
`readings.pre-installer-*.sqlite3` and contain unencrypted health data.
Uninstall leaves the database, backups, settings and transfer files untouched.
Keep a separate protected backup; the installer does not configure encryption.

One real monitor reading has been transferred successfully. The installer
still requires validation on a clean Windows machine. See the recovery
instructions below before restoring a backup; setup does not automatically
roll back the database.

### Prepare a signed Windows release

A release requires a publicly trusted code-signing certificate and access to
its protected private key. The certificate provider may require a hardware
token or a managed signing service. Do not put keys, passwords or tokens in
the repository. A self-signed certificate is not suitable for public release.

Sign the freshly built `MeaTabularBP.exe`, `OmblepyWorker.exe` and
`MeaTabulaBackup.exe` before compiling the installer. Use SHA-256 and a
certificate-provider-approved RFC 3161 timestamp service, and verify each
signature with `signtool verify /pa`. Treat a signing, timestamping or
verification warning or error as a failure. Work on copies of the build
outputs so the unsigned test installer and portable build remain unchanged.

Compile `installer\MeaTabula.iss` with `/DSignedBuild=1`, passing a compiler
sign-tool definition named `MeaTabulaSign` via `/S`. Configure that tool for
the certificate provider and include Inno Setup's `$f` file placeholder. Inno
Setup then signs the installer, its temporary setup copies and uninstaller.
Without that sign-tool definition, the signed build fails rather than falling
back to unsigned. For example, with a certificate accessible through the
current user's Windows certificate store, set the paths and values below to
match the provider and prepared staging folders:

```powershell
$iscc = 'C:\path\to\ISCC.exe'
$signtool = 'C:\path\to\signtool.exe'
$thumbprint = '<code-signing certificate thumbprint>'
$timestamp = '<provider RFC 3161 timestamp URL>'
$definition = 'MeaTabulaSign=$q' + $signtool + '$q sign /fd SHA256 /sha1 ' +
  $thumbprint + ' /tr $q' + $timestamp + '$q /td SHA256 $f'
& $iscc '/DSignedBuild=1' "/S$definition" `
  '/DBuildDir=C:\signing-stage\payload' `
  '/DBackupTool=C:\signing-stage\MeaTabulaBackup.exe' `
  '/DOutputDir=C:\signing-stage\installer' '.\installer\MeaTabula.iss'
if ($LASTEXITCODE -ne 0) { throw 'Signed installer build failed.' }
```

The staging payload and backup helper must already be signed and verified;
this example signs the installer components, not those input files. Provider
hardware or cloud-signing tools may need different arguments. Verify the
resulting installer and an installed uninstaller with `signtool verify /pa`,
and retest installation, upgrade and uninstall on a clean Windows machine.
Never modify signed files after verification.

Signing identifies the publisher and detects changes; it does not encrypt
user data or guarantee that Windows SmartScreen will show no warning.

The packaged beta stores readings in
`%USERPROFILE%\MeaTabula-Beta\SQLite_UserDate\readings.sqlite3`.
Source runs use `%USERPROFILE%\SQLite_UserDate\readings.sqlite3` on Windows
(`~/SQLite_UserDate/readings.sqlite3` on Linux).
Each reading has a permanent numeric `reading_id` primary key. The timestamp
remains unique for import matching, as in Omblepy's CSV merge.
Transfers add new timestamps without changing saved readings. If a timestamp
already exists with different values, it is skipped and reported as a
conflict; the existing values remain unchanged. This means multiple readings
with the same timestamp are not yet supported. The database is for one monitor/user.

Each transfer saves Omblepy's CSV in a separate folder under
`%LOCALAPPDATA%\MeaTabularBP\readings\tests`. Previous saved files are not
deleted. A transfer reads the monitor's stored measurements, including older
ones. The database and CSV files contain health data in plain text.
The history table shows "Movement detected" or "Irregular heartbeat noted"
when the corresponding device flag is 1, and leaves the cell blank when it is 0.
Other values are shown as unrecognized flags. Select a reading to see its raw
flags. These indicators report device flags, not a medical diagnosis.

## Session database

The database supports morning and evening sessions, with zero or more assigned
readings. More than one session may be recorded on the same day. Manual and CSV
readings and previously saved unassigned readings remain unassigned until
selected; a reading can belong to at most one session.

In Settings, enter usual wake and bed times in 24-hour HH:MM format and enable
**Automatically assign new Bluetooth readings**. This is off until configured.
The monitor's clock must be correct. Newly saved Bluetooth readings up to
30 minutes apart form a burst, bounded by the tracking day beginning at wake
time. A burst is morning if its first reading is less than six hours after
wake, otherwise evening. Sessions use the schedule saved when created; changing
settings does not reclassify them. A completed session is never changed by a
sync. Automatic grouping extends only automatically created sessions; existing
manual sessions are not changed. Readings that cannot be safely matched, including ambiguous matches and
readings before an existing burst, remain unassigned for review. In Measurement
Sessions, use **Select Unassigned** to review them and assign them manually.
Previously saved readings are not automatically reassigned. Newly transferred
historical readings use the settings in effect at transfer time; review their
assignments if your schedule has changed. Monitor timestamps have no timezone,
so clock changes and repeated local times may require manual review.

Select an automatic session to see timing guidance based on its first reading:
30 minutes to two hours after wake for morning, or two hours before bedtime
through bedtime and at least six hours after the latest preceding morning
session for evening. When no morning session is available, spacing is unknown.
These user-defined windows are convenience guidance, not a diagnosis or
clinical recommendation. Review labels and consult a clinician when needed.
Turning the feature off prevents further automatic assignment but does not
undo previous assignments.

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
to a version-9 database, `readings.pre-csv-import-<id>.sqlite3` when
adding CSV import provenance to a version-10 database, or
`readings.pre-auto-sessions-<id>.sqlite3` when upgrading version 11.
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

For source runs, on the first run after changing the SQLite folder, if the destination database
does not exist, the application copies the previous database and
schema-migration backups into `SQLite_UserDate` without overwriting existing
files. The original copies are retained at
`%LOCALAPPDATA%\MeaTabularBP\readings` on Windows or
`~/.mea-tabular-bp/readings` on Linux. Use the updated application after
relocation: older versions continue to use the old database and their new
readings will not automatically appear in the relocated database.
If the application reports an interrupted relocation, do not delete the
database or relocation lock; keep the original files and seek help to recover.

### Backup and restore

Select **Settings > Back up database...** and choose a new filename to create
a checked backup without overwriting existing files. Back up regularly to
protected, separate storage. Migration backups are not a substitute for
regular backups.

To restore a backup, close all copies of the app and other database tools.
Move the existing `readings.sqlite3` and any files named
`readings.sqlite3-wal`, `readings.sqlite3-shm` or `readings.sqlite3-journal`
together to a secure recovery folder without deleting them. Copy the backup
into the appropriate database folder above as `readings.sqlite3`, retaining
the original backup.
Restart the app and check the restored data; changes made after that backup
will not be present. Keep all files and seek help if recovery fails.

After this build has successfully opened a database, it records that the
database is required and reports an unexpectedly missing file. This cannot
detect prior loss or loss of both marker files. Backup files and transfer CSVs
contain unencrypted health data; use appropriate account permissions and device
and backup encryption. Where available, use Windows device encryption or
BitLocker, keep its recovery key secure and protect external backup storage
separately. Disk encryption does not prevent someone using the signed-in account
from reading these files. The app does not enable encryption or provide a
database password.

Report previews are removed when the report window closes. On the next start,
the app attempts to remove previews left by an interrupted app while leaving
previews used by other running instances alone. It reports files it cannot
remove. Older versions' system temporary files and temporary save files in a
chosen destination are not automatically removed; inspect them only after
closing the relevant viewers and applications. Deleted files are not guaranteed
to be securely erased.

Manual entry and CSV import ask for confirmation when systolic is not greater
than diastolic. Device transfers, history details and report previews also flag
zero, negative, non-integer or inconsistent values. These checks do not change
saved measurements, provide a diagnosis, or establish that other values are
valid. Check original values and consult a clinician when needed.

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
