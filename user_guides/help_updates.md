# Page 11

## Section 5: Getting Started with Mea Tabula

### 5.1 Before you begin

Mea Tabula is a Windows personal health-record application. Have your computer and any monitoring instructions from your healthcare professional available. A connected monitor is not needed to review readings already stored.

Open the supplied application or launcher. The Dashboard appears first. This guide describes the current build; screen size and Windows appearance can affect the layout.

Mea Tabula is a record-keeping aid, not a medical assessment, diagnostic system or substitute for professional advice. Retain an independent record of important information during beta use.

### 5.2 Finding your way around

Dashboard: View charts and open measurement, assessment and report tools.

Measurement History: Browse individual readings and manage their notes.

Measurement Sessions: Create morning and evening sessions and assign readings.

Statistics: Review descriptive figures for the History date range.

Medication Register: Maintain patient-entered medication information and events.

Settings: Save personal details, GP details, ranges and appearance.

Device Setup: Choose a supported model, find a nearby device and transfer readings.

About: View the application version, purpose and development credit.

Select the question-mark Help button to open this guide.

### 5.3 First-time setup

1. Open Settings and enter personal details if you intend to create a GP report. Check identification details carefully.

2. Save the personal blood pressure ranges agreed with your clinician; there are no default ranges. These and valid personal details are required for a GP report.

3. If using a monitor, pair it using your computer's Bluetooth settings, then configure it in Device Setup as described in Section 7.

4. Choose Dark mode in Settings if preferred. You can change chart accessibility separately on the Dashboard.

To add readings, use a configured monitor, Manual Entry or Import CSV. Then review Measurement History and keep an appropriately protected backup. These methods do not replace the measuring technique recommended by your clinician.

### 5.4 Where information is kept

Personal records are stored locally in a SQLite database. The packaged beta uses %USERPROFILE%\MeaTabula-Beta\SQLite_UserDate\readings.sqlite3 on Windows, separate from earlier versions. Device and appearance settings are stored beside it; transfer files and PDF previews may exist separately. See Section 13 before moving or restoring files.

# Page 12

## Section 6: Understanding the Dashboard

### 6.1 The main view

The Dashboard opens with the last seven calendar days, daily averages and Normal Vision. It shows one combined blood pressure and pulse chart, a summary and shortcuts to common tasks. Refresh reloads saved readings and personal ranges without changing the applied chart settings. Measurement Statistics opens the Statistics tab.

The left axis shows blood pressure in mmHg: each vertical pair joins a systolic and diastolic marker. The dashed pulse line uses the right-hand bpm axis. The axes adjust to the displayed values; shaded bands, when enabled, represent personal blood pressure ranges, not pulse ranges.

### 6.2 Choosing a period

Choose 24 Hrs, 7 Days, 30 Days or Custom. For Custom, enter or select From and To dates in DD/MM/YYYY format and choose Apply. Both dates are included. Custom can show longer periods; the Dashboard does not offer an All Readings preset.

24 Hrs means the current calendar day, not the preceding rolling 24 hours. The Dashboard period is independent of the Measurement History period. The last valid custom range remains in use until a new valid range is applied.

### 6.3 Daily averages and individual readings

Daily averages combines the included readings for each calendar day with equal weight. Days without readings have no point and the line does not bridge those gaps. Hover over a marker to see its date, reading count and values. For short periods, dates and counts appear below the chart where space permits.

Clear Daily averages to view individual readings and hover over a marker for its time and values. The 30 Days preset always shows daily averages. Individual-reading pulse lines may bridge gaps. Averages can conceal individual results; check Measurement History when needed.

### 6.4 Display filter

Display can show all individual measurements, morning-session readings or evening-session readings. Session displays use saved assignments, whether made automatically or by the patient, and exclude unassigned readings. The period filters measurement dates, not session dates. Review assignments in Measurement Sessions.

# Page 13

## Section 6: Understanding the Dashboard (continued)

### 6.5 Accessibility and personal ranges

Accessibility offers Normal Vision, Protanopia, Deuteranopia, Tritanopia and Dyslexia chart styles. Colour-blind options use differently shaped diastolic markers as well as colours. Dyslexia uses a cream background and darker text. Individual needs vary; these styles do not guarantee suitability for everyone.

Show personal ranges displays the current saved systolic and diastolic ranges as separate shaded bands and boundaries. It is unavailable until ranges are saved in Settings. Current limits apply to the entire chart and are not a record of historical targets.

Charts and statistics are descriptive. A point inside or outside a personal band is not a diagnosis or treatment recommendation. Follow advice agreed with your clinician.

### 6.6 Dashboard shortcuts

Synchronise transfers readings from the configured monitor. Manual Entry and Import CSV add readings without a monitor. Measurement Statistics opens the Statistics tab. Prompted BP Protocol opens the optional timer. Home Monitoring Assessment opens a temporary reviewed assessment. Generate GP Report lets you choose, preview and save a report.

### 6.7 Appearance and calendars

Settings offers light and dark application appearance; chart accessibility colours are controlled separately and PDF reports are unchanged. Application dialogs open centred on the main window. Calendar pickers open just below their calendar button, or above it when there is insufficient screen space. Help remains a separate window. Operating-system file pickers and message boxes use system appearance and positioning.

Help pages fit the window and resize with it. Select Larger page to zoom in, then use the mouse wheel to move vertically and Shift+mouse wheel to move horizontally. Focus the page to use the arrow keys or Page Up and Page Down.

# Page 14

## Section 7: Synchronising and Adding Blood Pressure Measurements

### 7.1 Before connecting a monitor

The model list contains monitors supported for basic reading by Omblepy. Only the Evolv has been tested with this application; other models require application-level hardware testing. Omron Complete ECG is not downloaded, and the HEM-7381T listing is for user 1 only.

Pair the monitor with the computer outside Mea Tabula, following the monitor and Windows instructions. Enable Bluetooth and put the monitor into its transfer mode. Mea Tabula does not pair devices or alter monitor settings; imports use monitor user 1.

### 7.2 Configure Device Setup

1. Open Device Setup and choose the correct Monitor model.

2. Select Find nearby devices. Choose your monitor from the discovered names and addresses, or enter its Bluetooth address manually.

3. Check the model and address against your own device. Nearby results can include unrelated Bluetooth devices; an advertised name does not prove a model.

4. Select Connect and save device and follow the transfer prompts. Wait for the result and review the imported readings in Measurement History.

After a successful transfer the chosen model, address and advertised device name are saved locally in device.json beside the database. Forget saved device removes those saved details, not the measurements. Device Setup also provides the Omblepy folder control; change it only if required for your installation.

### 7.3 Later transfers and conflicts

Put the paired monitor into transfer mode and choose Synchronise on the Dashboard. Follow the prompts and wait for completion. Progress indicates transfer stages, not necessarily a percentage of readings received.

Existing readings are not overwritten. A matching timestamp can be reported as a duplicate or conflict; review the outcome. A transfer with no new readings is not necessarily a fault. Each transfer keeps its own CSV folder under the local application data location described in Section 13.

### 7.4 Manual Entry

1. Choose Manual Entry on the Dashboard.

2. Enter the date, 24-hour time, systolic, diastolic and pulse for each reading. Use the calendar where helpful.

3. Add further rows as needed and edit the rows before saving.

4. Review the values and save the batch; then check Measurement History.

Every row must have a unique date and time. An invalid or conflicting row prevents the entire batch from being saved. Manual readings do not have device-recorded movement or heartbeat indicators; these are marked as not recorded.

# Page 17

## Section 9: Morning and Evening Measurement Sessions

### 9.1 What a session means

A session groups readings for a morning or evening occasion. You can assign readings yourself or enable optional automatic grouping for newly saved Bluetooth readings. Always review the assignments: the app cannot verify technique or decide whether a reading belongs to a clinical session.

### 9.2 Optional Bluetooth assignment

In Settings, enter usual wake and bed times in 24-hour HH:MM format and enable Automatically assign new Bluetooth readings. It is off until configured. Ensure the monitor clock is correct.

New Bluetooth readings up to 30 minutes apart form a burst within a tracking day beginning at wake time. A burst beginning less than six hours after wake is labelled morning; otherwise it is evening. Historical readings transferred later use the settings in effect at transfer. Review the labels, especially after schedule or clock changes.

The app does not automatically reassign existing readings, manual entries or CSV imports. It does not change completed sessions or extend manually created sessions. Ambiguous or unsafe matches remain unassigned. Select Unassigned in Measurement Sessions to review and assign them. Turning the feature off does not undo earlier assignments. Timing guidance is informational, not medical advice.

### 9.3 Manual session management

Open Measurement Sessions, choose a date and Morning or Evening, and select Start Session. Select the session and one or more readings, then choose Assign / Reassign Selected and confirm any move. Review the summary and choose Finish Selected when ready.

To change assignments in a completed session, first choose Resume Selected. Use Unassign Selected to remove eligible assignments. Delete Selected removes the session after confirmation, but not its readings. Refresh the lists after concurrent changes.

### 9.4 Prompted BP Protocol

The optional Dashboard timer prompts for a first reading after five minutes, pauses one minute and runs another three minutes before prompting for the second. It does not save or detect readings. Ensure actual readings are at least one minute apart and follow your clinician's advice. This timer sequence is not a NICE requirement.

Pink noise optionally plays during running phases, not during the pause or after completion. Reset restarts the sequence; use the computer's audio controls for volume. If the supplied WAV is unavailable, choose a local WAV when prompted.

# Page 18

## Section 10: Statistics, Personal Ranges and Home Monitoring Assessment

### 10.1 Descriptive statistics and snapshot

Statistics shows the count, average, minimum and maximum of systolic, diastolic and pulse readings in the active Measurement History date range. Change the range in History and reopen Statistics to refresh. Empty ranges show dashes. Averages are rounded to whole numbers, with halves away from zero.

The snapshot plots up to the latest four individual readings in that range. Numbers and arrows run oldest to latest; the adjacent table identifies each reading. Overlapping readings can share a point. The chart expands for outlying values.

The Blood Pressure UK chart uses purple for both numbers below 90/60, green for the reference area, yellow from systolic 120 or diastolic 80, and red from systolic 140 or diastolic 90. A low value (systolic below 90 or diastolic below 60) can appear outside purple. The table considers either number and uses the NHS home high threshold of 135/85, which may fall in yellow. Low+raised and Low+high identify mixed values; Check indicates invalid pressure values.

These are general visual guides, not diagnoses or personal targets. Follow your clinician's advice and seek medical advice for concerns or symptoms. Sources: Blood Pressure UK, What do the numbers mean?; NHS, High blood pressure.

### 10.2 Personal ranges

In Settings, enter the four systolic and diastolic limits agreed with your clinician, then choose Save Ranges. Values must be positive whole numbers and each lower limit must not exceed its upper limit. There are no defaults. The chart and report use current saved ranges, not a history of earlier targets.

### 10.3 Home Monitoring Assessment

Choose Home Monitoring Assessment on the Dashboard, enter a start date (day 1) and end date, and select Load readings. Review and confirm the readings that belong to the period, including day 1. Calculate assessment to review the average and notes. Confirmed day-one readings remain visible but are excluded from that assessment's average; unselected readings are not included.

The screen flags missing days or sessions, unassigned or date-mismatched sessions, and short intervals. Automatic sessions use wake-based tracking days, including after-midnight readings; other readings use calendar dates. The app cannot verify posture, device accuracy or actual technique. This is not a diagnosis or a claim of NICE compliance.

The selection is temporary. To include it in a report, open the report from the assessment and include its entire period and all loaded overnight reading dates. If readings or assignments change, reload and review the assessment.

# Page 20

## Section 12: Generating and Reviewing GP Reports

### 12.1 Before generating a report

Save valid personal details and all four personal blood pressure range limits in Settings. GP details are optional. Check the patient's identity and discuss the report with a healthcare professional. It is a patient-controlled record, not a clinical assessment. The app does not email reports.

### 12.2 Choose the period and contents

Choose Generate GP Report on the Dashboard, or open it from a reviewed Home Monitoring Assessment. Select 24 Hrs (today), Last 7 days, Last 30 days or an inclusive Custom period. A report covers at most one year.

Choose whether to include the Statistics snapshot, medication register, patient-reported medication events and their notes, observations, and measurement notes. When offered, the reviewed assessment can also be included. Statistics is optional and for information only; the descriptive measurement summary is always included.

Choose Preview PDF and review the whole report, patient identity, period and selected sections. Changing any report option invalidates the preview: generate and review a new one before selecting Save reviewed PDF. A later database change does not alter the already generated preview.

### 12.3 Chart and statistics

One landscape page shows the Dashboard's combined blood pressure and pulse chart for the report period. It carries the Dashboard display filter, accessibility palette, daily-average setting and personal-range visibility. The 30-day preset always shows daily averages. The chart filter does not change the report summary or detailed history.

Daily averages include each chart-filtered reading equally, including day 1, and are not session or assessment averages. The optional Statistics snapshot shows up to four latest individual readings in the report period, irrespective of the Dashboard session filter. Its colours and table are an informational visual guide, not a diagnosis.

An included assessment must fit completely within the report period, including day 1 and the calendar dates of all loaded overnight readings. It lists all loaded readings, including those not selected. If assessment data has changed, reload and review it before generating a preview.

### 12.4 Privacy and PDF handling

Saved PDFs are snapshots and are not encrypted by the app. Preview files contain patient information; close the viewer and report window to allow cleanup. The app reports cleanup failures and a crash can leave temporary files. Protect files and use a secure channel accepted by the recipient. Windows Arial fonts are required; unsupported text is reported rather than silently altered.

# Page 21

## Section 13: Backups, Data Protection and Recovery

### 13.1 Understanding the files

The packaged beta stores its database at %USERPROFILE%\MeaTabula-Beta\SQLite_UserDate\readings.sqlite3 on Windows. Device and appearance settings and database backups are stored alongside it. Transfer CSV files are in %LOCALAPPDATA%\MeaTabularBP-Beta\readings\tests.

The beta starts with an empty database, separate from earlier installations. Reinstalling or upgrading the beta preserves its own readings. Running from source uses %USERPROFILE%\SQLite_UserDate\readings.sqlite3 and %LOCALAPPDATA%\MeaTabularBP\readings\tests instead.

These files, reports and temporary previews may contain health or identifying information and are not protected by application-level encryption. Restrict computer access, protect backups and use encryption and secure sharing appropriate to your circumstances.

### 13.2 Making and checking backups

Use Settings > Back up database to create a checked backup. Keep an additional protected copy in a separate location, record its date and application version, and periodically check that it is accessible. Close the application before copying database files manually. Include settings and relevant transfer files if needed.

Database upgrades and the beta installer may create verified backups alongside the database. These are useful safeguards but do not replace a separate backup. Older builds may be unable to open upgraded databases.

### 13.3 Recovery precautions

Stop using the affected copy and preserve the current files, even if they appear damaged. Reinstalling the application does not restore the database. An older backup may not contain newer readings or notes. Verify the backup date and compatibility, obtain technical help if uncertain, and review recovered information before resuming use.

# Page 22

## Section 14: Troubleshooting

### 14.1 The application, chart or Statistics appears empty

Check the Windows account and database. Broaden the Measurement History period for Statistics. The Dashboard has an independent period and Display filter; morning and evening modes exclude unassigned readings. Custom dates require Apply. Days without readings have no daily-average point. Enlarge the window if instructed.

### 14.2 A monitor is not found or transfer fails

Check Bluetooth is enabled, the correct monitor is paired in Windows and the monitor is in transfer mode. In Device Setup confirm the model, nearby name and Bluetooth address; a discovered name alone does not prove identity. Retry Find nearby devices or enter the correct address, then retry transfer. Use Show technical details or View error log if needed.

Only Evolv has been tested with this application. Other listed models have basic Omblepy support but need app-level testing. The error log excludes measurements and raw device output.

### 14.3 A Bluetooth reading is unassigned

Check that automatic assignment is enabled and wake and bed times are saved. It applies only to newly saved Bluetooth readings; existing, manual and CSV readings are not automatically reassigned. Ambiguous matches can remain unassigned. Review them using Select Unassigned in Measurement Sessions and assign them manually where appropriate.

### 14.4 Manual or CSV import does not save

For manual entry, check every required value and ensure each date and time is unique and does not conflict with stored readings. An invalid or conflicting row stops the whole batch. For CSV, check UTF-8 encoding, the header, mapped required columns, date format, times and optional flags. Preview again after corrections. Invalid rows stop import; existing timestamps are skipped rather than overwritten.

### 14.5 Assessment or report cannot be previewed

Check saved required personal details and ranges, the selected report period and the one-year limit. An included assessment must fit within that period, including overnight measurement dates. If assessment data has changed, reload and review the selection. Changing a report option requires a fresh preview before saving. Read any error rather than assuming a PDF was saved.

### 14.6 No pink noise is heard

Tick Pink noise and check the stopwatch is running. Playback is silent during the one-minute pause and after completion. Check computer volume and audio output; if prompted, select an available local WAV file.

# Page 23

## Section 15: Frequently Asked Questions

### Do I need a monitor?

No. You can review saved readings, enter them manually or import a suitable CSV. Bluetooth transfer requires a supported, paired monitor. Only Evolv has been tested with this app; other listed models need further app-level testing.

### Does the timer save readings?

No. It only prompts you and cannot detect a reading or verify technique. Ensure actual readings are at least one minute apart and follow your clinician's instructions. The timer sequence itself is not a NICE requirement.

### Are day-one readings deleted?

No. Confirmed day-one readings remain visible but are excluded from the Home Monitoring Assessment average. The readings remain in the database, and ordinary statistics are unchanged.

### Can I change a session?

Yes. Resume a completed session before changing assignments. Deleting a session removes its classification, not the underlying readings. Bluetooth automatic assignment is optional and should be reviewed.

### Why do the chart and Statistics differ?

The Dashboard and History have separate date filters; Statistics uses History's range. Dashboard session modes include only assigned readings. Daily averages combine readings by calendar date, and the 30 Days preset always uses averages. The snapshot instead shows up to four individual readings. Review the dates and display settings.

### Are snapshot colours a diagnosis?

No. They are a general visual guide, not personal targets or a diagnosis. A low value may fall outside purple, and the NHS home high threshold of 135/85 may fall in yellow. Follow personal advice and discuss concerns with a clinician.

### Does a missing medication event mean a missed dose?

No. Medication events are patient-reported and unverified. A missing event cannot establish whether a dose was taken.

### Does the application send or encrypt my report?

No. Review and save the PDF yourself, protect it, and use a secure channel accepted by the recipient. The app does not email or encrypt the report.

### What does the application version mean?

The About tab shows the installed version. Versions use MAJOR.MINOR.PATCH: major changes may be incompatible, minor changes add features, and patches fix issues. Before version 1.0, minor updates can also include incompatible changes. A beta suffix identifies a pre-release; the number after it distinguishes successive betas. The installer uses the same version as its application build. Database schema versions are separate.

### A final reminder

Mea Tabula helps organise personal records alongside professional care. It does not diagnose illness, recommend treatment or provide emergency assessment. Seek appropriate professional advice if you are concerned; do not delay assistance because the application is unavailable.
