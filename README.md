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

The application opens on **Dashboard**. To import readings, choose
**Synchronise**, put the paired monitor into Bluetooth transfer mode, and
select **Start synchronisation**. The progress bar advances as transfer stages
complete, and the window reports the outcome. Configure the Omblepy folder
and Bluetooth address on **Device Transfer**, which can also start a transfer.
Use **Refresh** to reload Dashboard readings and personal ranges while retaining
the current chart settings. **Measurement Statistics** opens the Statistics tab.
Import CSV is not yet connected.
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

**Chart display** selects all individual measurements or only readings
explicitly assigned to morning or evening sessions. Session modes exclude
unassigned readings and do not infer sessions from the time of day. The date
range filters measurement dates, not session dates. Raw dots show individual
assigned readings; trend lines use the selected readings rather than a separate
average for each session.

On **Measurement Sessions**, select a date and morning or evening, then start
a session. Select the session and one or more measurements to assign them.
Moving already-assigned measurements requires confirmation. Finish a session
when ready; resume it before changing its assignments. Session summaries
show whole-number measurements or averages and are descriptive only. No
measurements are automatically assigned based on their time.
To delete a session, select it and choose **Delete Selected**. After
confirmation, its measurements become unclassified; they are not deleted.

Each trend point averages all readings in its time bucket and its immediately
adjacent buckets, weighting each reading equally. Empty buckets are not skipped.
Buckets are hourly for one day, daily for seven days, consecutive seven-day
blocks for 30 days, and monthly for All Readings. All Readings covers the
current and preceding 11 calendar months through today. Custom ranges use
hourly, daily, weekly or monthly buckets for spans of 1, up to 7, up to 30,
or more than 30 days respectively. Week 1 starts at the beginning of the range.
Trend curves connect available points and may bridge gaps without measurements.
Hover over a dot to see its reading, or a trend point to see the dates and
average of its contributing readings. Blood pressure and hover Bpm are rounded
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
averages. The charts show individual readings; no adherence or diagnosis is
inferred. Save valid personal details in Settings first. Preview the PDF, verify
the identity and content, then choose **Save reviewed PDF**. Changing an option
requires a new preview. The PDF is a snapshot and is not updated when the
database changes. The app does not email it.

When observations are included, the detailed history shows movement and
irregular-heartbeat icons when the device flags them. Other flag values are
labelled as unrecognized. Measurement notes appear beside their readings only
when that option is selected.

Previews are local temporary files containing patient information; close the
viewer and report window to remove them. If cleanup fails, the app displays the
file paths so you can address the problem. A crash may leave temporary files
behind. Saved PDFs are not encrypted by the app; protect them and share only
through a secure channel approved by the practice. Windows Arial fonts are
required; unsupported text is reported rather than silently altered.

On **Dashboard**, select **Show personal blood pressure ranges** to display the
saved systolic and diastolic range bands on the blood-pressure chart. Their
values appear beside the checkbox.
The bands use the current ranges across the entire selected date range, not
historical ranges. The option is unavailable until ranges are saved. Smoothed
averages can hide individual readings outside the ranges; use raw or hybrid
mode to see them.

## Data and privacy

The database is stored at
`%USERPROFILE%\SQLite_UserDate\readings.sqlite3` on Windows. On Linux, the
intended location is `~/SQLite_UserDate/readings.sqlite3`. Database backups
are stored alongside the database. Omblepy's transfer CSV files are kept
separately under `%LOCALAPPDATA%\MeaTabularBP\readings\tests` on Windows.
The manual-entry upgrade creates a verified `readings.pre-manual-readings-*.sqlite3`
backup of a version-9 database. Older application builds cannot open the
upgraded database.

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
