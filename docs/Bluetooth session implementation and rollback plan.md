# Bluetooth session implementation and rollback plan

## Implementation

1. Add opt-in wake and bed settings with no default schedule. Back up and
   validate the database before applying an additive, versioned migration.
2. During Bluetooth sync, group newly saved device readings into bursts. Use
   the first reading to classify the burst and the wake time to identify the
   tracking day. Preserve existing assignments and completed sessions; leave
   ambiguous readings for review. Manual and CSV entry remain unchanged.
3. Store the schedule used for each automatic session so later settings changes
   do not silently reclassify it. Display non-diagnostic timing guidance and
   allow assignments to be reviewed using the existing session workspace.
4. Support tracking days crossing midnight in assessments and reports without
   changing the interpretation of existing manual sessions. Do not silently
   reassign older, previously saved readings.
5. Test boundaries, repeated syncs, completed sessions, concurrent changes,
   migration, backup restoration, manual workflows and overnight reporting.
   Validate the transfer separately with a real monitor.

## Rollback

- Turn off automatic assignment in settings to stop future automatic grouping.
  Existing sessions remain available for review and manual correction.
- Before upgrading, keep the previous installer and create a separate checked
  database backup. Migration also creates an integrity-checked backup alongside
  the database. Protect these files as unencrypted health data.
- For a full rollback, close every app instance, preserve a separate copy of the
  upgraded database and its associated files, reinstall the previous application,
  and restore the pre-migration backup using the
  [backup and restore procedure](<BP Test Display.md#backup-and-restore>).
  Test this on copies before relying on it.
- The pre-migration backup does not contain later readings or edits. Preserve
  the upgraded database and arrange a separately verified transfer of any later
  data before restoring; do not assume the older application can read the newer
  schema.
