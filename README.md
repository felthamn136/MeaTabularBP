# MeaTabularBP

MeaTabularBP is a work-in-progress personal blood pressure application. It
imports readings from a paired Omron Evolv using
[Omblepy](https://github.com/felthamn136/omblepy) and stores them locally in
SQLite.

Development and Bluetooth testing are currently on Windows. Linux support is
planned but has not yet been tested.

## Current features

- View dashboard charts of individual blood-pressure and pulse readings and trends,
  filtered by explicitly assigned morning or evening sessions.
- Display the Mea Tabula graphic in the upper-right corner of each application tab.
- View saved measurements newest or oldest first, including movement and
  heartbeat indicators and the device's raw flags in the selected details.
- Filter history by today, the last 7 or 30 calendar days, all readings, or
  an inclusive custom date range entered manually or selected with calendars.
- View whole-number averages, minimums and maximums for the Measurement History
  date range on the Statistics tab.
- Transfer readings from an already-paired monitor. Existing readings are
  never overwritten; conflicting timestamps are reported.
- Enter and edit multiple manual measurements before saving them to history.
- Give each reading a persistent numeric ID; timestamps remain unique for
  the current import duplicate check.
- Add, edit or delete one optional note per reading, with a metadata-only
  audit trail and protection against conflicting edits.
- Save and edit personal systolic and diastolic ranges in Settings.
- Save and edit patient identification and contact details locally in Settings.
- Save and edit optional GP practice contact details in Settings.
- Start, finish and resume morning or evening measurement sessions, explicitly
  assign readings, and review descriptive session summaries.
- Maintain a patient-entered medication register and explicitly reported
  medication events.
- Browse and search the complete user guide offline in a separate Help window, with
  the original page layout preserved.
- Preview and save a patient-controlled GP report with identification,
  measurement summaries, explicitly assigned sessions, graphs and selected
  optional medication information and notes.

## Run from source on Windows

Install Python with Tkinter, then initialize the Omblepy submodule and install
its dependencies:

```powershell
git submodule update --init --recursive
python -m pip install -r .\requirements.txt -r .\omblepy\requirements.txt
python .\bp_test_display.py
```

## Windows test installer

The test installer installs per user and includes Python, SQLite, Omblepy and
its Python dependencies. On a new Windows profile, the app creates a database
with no user records on first launch. Reinstallation or an upgrade preserves
an existing database; it does not clear it. Close every copy of the app before
installing or upgrading, and do not reopen it until setup finishes. If a database
is found, setup first creates a checked `readings.pre-installer-*.sqlite3`
backup alongside it; a failed backup stops setup before application files are
installed. Setup does not create, migrate or delete the readings database.
Uninstall removes the application but leaves the database, backups, settings
and transfer files in place.

Installer backups contain health data and are not encrypted by the app. Keep
separate protected backups too; a backup only contains data saved when it was
made. Restore instructions are below. The installer is a test build, is not
code-signed, and still needs testing on a clean Windows machine. One real
monitor reading has been transferred successfully. Windows may show an
unsigned-publisher warning.

The application opens on **Dashboard** at 1280 × 720 and can be resized. To set
up a monitor, open **Device
Settings**, choose its model, put the paired device into Bluetooth transfer
mode and select **Find nearby devices**. Choose your monitor by name and
address, or enter its address manually, and select **Connect and save device**.
Nearby Bluetooth names do not prove the model; confirm the device yourself. The
app imports user 1 into the current person's database and does not pair devices
or change monitor settings. Only the Evolv has been tested with this app; the
other listed models have basic readout support in Omblepy but need app-level
hardware testing.

Select **Help** to open the bundled user guide in a separate window without an
internet connection. You can keep it open while using the application.
Choose a section or use **Previous page** and **Next page**. Search finds
matching pages; select **Find next page** again to continue. Use **Larger page**
and the scrollbars as needed. The guide keeps its original page appearance;
the Help controls follow the application's appearance setting.

After a successful transfer, the model, address and advertised name are saved
locally in `device.json` beside the readings database. **Forget saved device**
removes those details; the readings database is unchanged. For later transfers,
put the paired monitor into transfer mode and choose **Synchronise** on the
Dashboard. The progress bar advances as transfer stages complete, and the
window reports the outcome. **Device Settings** also allows changing the
Omblepy folder and starting a transfer.
Use **Refresh** to reload Dashboard readings and personal ranges while retaining
the current chart settings. **Measurement Statistics** opens the Statistics tab.
Choose **Import CSV** to map and preview a comma-separated UTF-8 CSV with a
header row. Select its date format explicitly; dates may include a time or use
a separate time column. Map systolic, diastolic and pulse; movement and
heartbeat flags (0 or 1) and notes are optional. Missing flags are marked not
recorded. Only mapped columns are imported. Invalid rows stop the import;
matching timestamps are skipped as duplicates or conflicts and existing
measurements and notes are never overwritten.
Choose **Manual Entry** to enter a date, 24-hour time, systolic, diastolic and
pulse for each measurement. Add rows as needed and edit them before saving.
Use the calendar icon beside a date field to choose a date.
Every row must have a unique date and time; an invalid or conflicting row
prevents the entire batch from being saved. Manual readings do not have
device-recorded movement or heartbeat indicators and are marked accordingly
in history and reports.
If synchronisation fails, a centred message offers troubleshooting guidance
and access to the error log. The log is stored beside the readings database
and excludes measurements and raw device output.

**Statistics** shows the count, averages, minimums and maximums for systolic,
diastolic and pulse readings in the active Measurement History date range.
Change that range in Measurement History; Statistics reloads when opened.
Empty ranges show dashes. Averages are rounded to the nearest whole number,
with halves rounded away from zero. These statistics are descriptive only.

On **Dashboard**, the default is today's individual measurements, Normal
Vision, Straight Lines (Raw), and personal ranges shown when saved. **24 Hrs**
covers the current calendar day, rather than a rolling 24-hour window. Choose a
chart date range and **Chart line style**:

- **Straight Lines (Raw)** (default) connects individual readings without smoothing.
- **Smoothed Trend Line** shows a moving average, which can hide individual spikes.
- **Hybrid (Raw Dots + Smooth Line)** shows individual readings as
  dots alongside the moving average.

For the **30 Days** preset, dots instead represent each day's average blood
pressure and pulse; days without readings have no dot. Straight lines connect
these daily averages. Both smoothed styles show daily-average dots alongside a
three-day moving-average line. Hovering over a dot shows its date and reading count.

**Chart display** selects all individual measurements or only readings
explicitly assigned to morning or evening sessions. Session modes exclude
unassigned readings and do not infer sessions from the time of day. The date
range filters measurement dates, not session dates. Outside the 30 Days preset,
raw dots show individual assigned readings; trend lines use the selected
readings rather than a separate average for each session.

On **Measurement Sessions**, select a date and morning or evening, then start
a session. Select the session and one or more measurements to assign them.
Moving already-assigned measurements requires confirmation. Finish a session
when ready; resume it before changing its assignments. Session summaries
show whole-number measurements or averages and are descriptive only. No
measurements are automatically assigned based on their time.
To delete a session, select it and choose **Delete Selected**. After
confirmation, its measurements become unclassified; they are not deleted.

For guided timing, choose **Prompted BP Protocol** on
the Dashboard. Start the stopwatch: it prompts for the first reading at five
minutes, pauses for one minute, then runs another three minutes before prompting
for the second reading and stopping. Reset restarts the process. The timer
cannot detect actual readings: ensure they are at least one minute apart. The
popup summarises the NICE home-monitoring guidance; the specific timer sequence
is a prompting aid, not a NICE requirement. It does not save readings.
Optionally tick **Pink noise** to loop a local WAV file while the stopwatch runs;
playback stops during the one-minute pause, when the timer finishes, on reset or
when the window closes. The supplied recording is included in the application;
if unavailable, choose a local WAV file. Adjust listening volume using the
computer's audio controls. [AudioCheck](https://www.audiocheck.net/) states that
its tests are for personal and educational use; commercial use requires permission.

For an optional **Home Monitoring Assessment**, choose the monitoring start
(day 1) and end dates, load the readings, and explicitly confirm those that
belong to the assessment. Confirm day-one readings too: they are displayed
but excluded from the assessment average. Unselected readings are not used.
The screen lists the included readings and flags missing confirmations,
unassigned or mismatched sessions, and short intervals between confirmed
readings in the same session. Session labels and timestamps are patient-provided;
posture, waking hours, device accuracy and device flags are not verified.
Review all notes with a clinician; this assessment is not a diagnosis or a
claim of NICE compliance.

The assessment is temporary and does not change the database, session
assignments, charts or ordinary statistics. Choose **Open GP report with this
assessment** to include its average, reading list and warnings in a separate
report section, or uncheck the assessment option in the report dialog. The
section lists all loaded readings, including those not selected. The report
period must cover the entire assessment, including day 1. If readings
or session assignments change before the report preview, reload and review
the assessment. Closing the assessment discards its selection; a saved PDF
retains the reviewed snapshot.

Each trend point averages all readings in its time bucket and its immediately
adjacent buckets, weighting each reading equally. Empty buckets are not skipped.
Buckets are hourly for one day, daily for seven and 30 days, and monthly for
All Readings. All Readings covers the
current and preceding 11 calendar months through today. Custom ranges use
hourly, daily, weekly or monthly buckets for spans of 1, up to 7, up to 30,
or more than 30 days respectively. Week 1 starts at the beginning of the range.
Trend curves connect available points and may bridge gaps without measurements.
Hover over a dot to see its reading or daily average, or a trend point in other
periods to see the dates and average of its contributing readings. Blood pressure and hover Bpm are rounded
to whole numbers, with halves rounded away from zero; plotted Bpm averages
retain their fractional values.

Chart axes span the selected dates on both graphs. A single day has hourly
labels, seven days show weekday and AM/PM, and 30 days show Day 1 through
Day 30, starting with the oldest day. AM/PM describes the measurement time,
not an assigned session. Vertical scales use rounded intervals
and expand to include the displayed readings and personal ranges. GP report
graphs show individual readings across the selected reporting period; for
all measurements they span the first through last measurement dates.

The **Accessibility** selector offers Normal Vision, Protanopia,
Deuteranopia, Tritanopia and Dyslexia chart styles. Colour-blind options also
use different line and marker styles for systolic and diastolic readings.
The Dyslexia option uses a soft cream background, charcoal text and subtle
gridlines; individual preferences vary.

On **Settings**, enter all four personal blood-pressure range limits in mmHg and
select **Save Ranges**. Enter positive whole numbers; each lower limit must
be no greater than its upper limit. No ranges are supplied by default. Use
ranges agreed with your clinician. Settings warns about unsaved changes and
conflicting edits from another window.

Use **Dark mode** in Settings to switch the application controls and in-app
dialogs between dark and light appearances. The choice is saved locally in
`appearance.json` beside the readings database. Charts retain their selected
accessibility colours, PDF reports are unchanged, and system dialogs follow
the operating system's appearance.

Settings also has **Personal details**, saved separately using **Save Details**.
Name, date of birth (DD/MM/YYYY), address line 1, town/city, postcode and
telephone are required. The other fields, including CHI and health reference
numbers, are optional. Check the details carefully for patient identification.
They are stored locally in the readings database, without application-level
encryption; protect the database and its backups.

Use **General practitioner details** in Settings to save or edit the practitioner's
name and practice contact information. All fields are optional. Before emailing a blood pressure
report, check that the practice accepts reports by email and can receive
patient-identifiable information securely. The app does not currently email reports.

On **Medication Register**, add or edit medications using the information
prescribed by your clinician. Strength, schedule and dates are optional
free-text/date fields; the app does not provide treatment or dosage advice.
Archive a medication to retain its history; edit its status to restore it.
Record or edit events as **Taken**, **Not taken** or **Unsure**, with an
optional actual time and notes. Entries are patient-reported and unverified:
no entry does not mean a missed dose or non-compliance, and no compliance
percentage is inferred. Changing a medication's name also changes its label
on linked events, so the app asks for confirmation. These records are stored
locally without application-level encryption; protect the database and backups.

On **Dashboard**, select **Generate GP Report** to choose an inclusive
reporting period and optional medication register, patient-reported medication
events (including their notes), observations and measurement notes. The register shows its
current entries, including archived entries; events and measurements are
filtered to the period. Session averages include only explicitly assigned
measurements dated within the period, so they may differ from full session
averages. No adherence or diagnosis is inferred. Save valid personal details and
personal blood-pressure ranges in Settings first. Reports cover at most one year;
choose 24 Hrs (today), 7 days, 30 days, 12 months or an inclusive custom period.
The blood-pressure and pulse charts each occupy a landscape page; the other
pages are portrait. Charts use
the Dashboard's selected display, line style and accessibility colours, with
personal ranges always shown on the blood-pressure chart. The 30-day preset
plots daily averages; a custom period retains the Dashboard's custom scaling.
The chart display filter affects charts only, not the summary or detailed
history. Preview the PDF, verify the identity and content, then choose
**Save reviewed PDF**. Changing an option requires a new preview. The PDF is a
snapshot and is not updated when the database changes. The app does not email it.

When observations are included, the detailed history shows movement and
irregular-heartbeat icons when the device flags them. Other flag values are
labelled as unrecognized. Measurement notes appear beside their readings only
when that option is selected.

Previews are local temporary files containing patient information; close the
viewer and report window to remove them. If cleanup fails, the app displays the
file paths so you can address the problem. On the next start the app also tries
to remove previews left by an interrupted app, without removing previews in use
by another instance. Files from older versions are not automatically removed
from the system temporary folder. A crash can also leave a temporary save file
in the selected destination folder. Saved PDFs are not encrypted by the app;
protect them and share only through a secure channel approved by the practice.
Windows Arial fonts are required; unsupported text is reported rather than
silently altered.

On **Dashboard**, select **Show personal blood pressure ranges** to display the
saved systolic and diastolic range bands on the blood-pressure chart. Their
values appear beside the checkbox.
The bands use the current ranges across the entire selected date range, not
historical ranges. The option is unavailable until ranges are saved. Smoothed
averages can hide individual readings outside the ranges. To see individual
readings, use raw or hybrid mode with a period other than 30 Days, or consult
Measurement History.

## Data and privacy

The database is stored at
`%USERPROFILE%\SQLite_UserDate\readings.sqlite3` on Windows. On Linux, the
intended location is `~/SQLite_UserDate/readings.sqlite3`. Migration backups
are stored alongside the database. Omblepy's transfer CSV files are kept
separately under `%LOCALAPPDATA%\MeaTabularBP\readings\tests` on Windows.
The manual-entry upgrade creates a verified `readings.pre-manual-readings-*.sqlite3`
backup of a version-9 database. The CSV import upgrade creates a verified
`readings.pre-csv-import-*.sqlite3` backup of a version-10 database. Older
application builds cannot open the upgraded database.

Choose **Settings > Back up database...** to create a checked SQLite backup at
a new location. Existing files are never overwritten. Keep a protected copy on
separate storage and repeat backups after making changes; migration backups
alone are not a regular backup.

To restore, first close every copy of the app and any other program using the
database. In `SQLite_UserDate`, move the existing `readings.sqlite3` and any
`readings.sqlite3-wal`, `readings.sqlite3-shm` and `readings.sqlite3-journal`
files together to a separate, secure recovery folder; do not delete them.
Copy the chosen backup into `SQLite_UserDate` and name the copy
`readings.sqlite3`, leaving the backup itself unchanged. Restart the app and
check the restored data. A backup contains only the data saved when it was made;
later changes will not appear. If the restored database cannot be opened, keep
all files and seek help rather than creating an empty replacement.

The app records that a database has been initialized and reports it missing
instead of silently replacing it. This protection starts once this build has
successfully opened the database; it cannot detect a missing database if its
markers have also been removed.

The database, backups, transfer CSV files and exported reports contain health
data without application-level encryption. Use a separate Windows account and
appropriate account permissions. Where available, enable Windows device
encryption or BitLocker and keep the recovery key secure; protect external
backup storage separately. Disk encryption does not prevent someone using your
signed-in account from reading these files. The app does not enable encryption
or provide a database password, and file deletion does not guarantee secure
erasure.

Manual entry and CSV import ask you to check values when systolic is not greater
than diastolic. Device transfers, selected history details and report previews
also flag zero, negative, non-integer or inconsistent values. Warnings do not
alter stored readings, diagnose a condition or establish that other values are
valid. Review the original measurement and consult your clinician as needed.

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
