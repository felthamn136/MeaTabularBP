"""Consistent, patient-selected data for a GP report."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional

from .gp_details import GPDetails, validate_gp_details
from .dashboard import CHART_DISPLAY_MODES, CHART_PALETTES, DEFAULT_LINE_STYLE, LINE_STYLES
from .home_assessment import HomeAssessment, validate_report_assessment
from .medications import (
    EventInput, Medication, MedicationInput, MedicationEvent, validate_event, validate_medication,
)
from .personal_details import PersonalDetails, validate_personal_details
from .schema import connect_database, initialize_database
from .targets import Targets, validate_targets


@dataclass(frozen=True)
class ReportOptions:
    start: Optional[date]
    end: Optional[date]
    include_medications: bool
    include_events: bool
    include_notes: bool
    include_observations: bool
    chart_period: str = "Custom"
    palette: str = "Normal Vision"
    line_style: str = DEFAULT_LINE_STYLE
    chart_display: str = "Individual Measurements"
    assessment: Optional[HomeAssessment] = None
    daily_averages: bool = True
    show_ranges: bool = True
    include_statistics: bool = False

    def contains(self, day):
        return self.start is not None and self.end is not None and self.start <= day <= self.end


def earliest_report_date(end):
    if end.year == 1:
        return date.min
    try:
        previous = end.replace(year=end.year - 1)
    except ValueError:
        previous = end.replace(year=end.year - 1, day=28)
    return previous + timedelta(days=1)


def validate_report_options(options):
    if options.start is None or options.end is None or options.start > options.end:
        raise ValueError("Choose a valid reporting period.")
    if options.start < earliest_report_date(options.end):
        raise ValueError("The reporting period cannot exceed one year.")
    if options.chart_period not in ("24 Hrs", "7 Days", "30 Days", "Custom"):
        raise ValueError("Choose a valid chart period.")
    if options.chart_period != "Custom":
        days = {"24 Hrs": 1, "7 Days": 7, "30 Days": 30}[options.chart_period]
        if (options.end - options.start).days != days - 1:
            raise ValueError("The chart period does not match the reporting dates.")
    if options.palette not in CHART_PALETTES or options.line_style not in LINE_STYLES:
        raise ValueError("Choose a valid chart accessibility and line style.")
    if options.chart_display not in CHART_DISPLAY_MODES:
        raise ValueError("Choose a valid chart display.")


@dataclass(frozen=True)
class ReportReading:
    timestamp: datetime
    systolic: int
    diastolic: int
    pulse: int
    movement: int
    heartbeat: int
    session_id: Optional[int]
    note: str
    manual: bool = False
    imported: bool = False
    movement_recorded: bool = True
    heartbeat_recorded: bool = True


@dataclass(frozen=True)
class ReportSession:
    session_id: int
    session_date: date
    period: str
    status: str
    readings: tuple
    automatic: bool = False
    wake_time: Optional[str] = None


@dataclass(frozen=True)
class ReportEvent:
    event: MedicationEvent
    medication_name: str


@dataclass(frozen=True)
class ReportData:
    options: ReportOptions
    generated_at: datetime
    patient: PersonalDetails
    gp: Optional[GPDetails]
    targets: Optional[Targets]
    readings: tuple
    sessions: tuple
    medications: tuple
    events: tuple


def load_report_data(database, options: ReportOptions):
    validate_report_options(options)
    if not database.is_file():
        raise ValueError("Save the patient's personal details in Settings before generating a report.")
    initialize_database(database)
    with closing(connect_database(database, read_only=True)) as connection:
        connection.execute("BEGIN")
        patient_row = connection.execute(
            """SELECT name, date_of_birth, address_line_1, address_line_2, town_city, county,
                      postcode, telephone, email, chi_number, health_reference FROM personal_details WHERE id = 1"""
        ).fetchone()
        if patient_row is None:
            raise ValueError("Save the patient's personal details in Settings before generating a report.")
        patient = PersonalDetails(*patient_row)
        try:
            validate_personal_details(patient)
        except ValueError as exc:
            raise ValueError(f"Check the patient's personal details in Settings: {exc}") from exc
        gp_row = connection.execute(
            """SELECT practitioner_name, practice_name, address_line_1, address_line_2, town_city,
                      county, postcode, telephone, email FROM gp_details WHERE id = 1"""
        ).fetchone()
        gp = GPDetails(*gp_row) if gp_row is not None else None
        if gp is not None:
            validate_gp_details(gp)
        target_row = connection.execute(
            "SELECT systolic_lower, systolic_upper, diastolic_lower, diastolic_upper FROM personal_targets WHERE id = 1"
        ).fetchone()
        if target_row is None:
            raise ValueError("Save your systolic and diastolic ranges in Settings before generating a report.")
        targets = Targets(*target_row)
        validate_targets(targets)

        note_field = "COALESCE(n.note_text, '')" if options.include_notes else "''"
        note_join = "LEFT JOIN measurement_notes n ON n.reading_id = r.reading_id" if options.include_notes else ""
        reading_rows = connection.execute(
            f"""SELECT r.datetime, r.sys, r.dia, r.bpm, r.mov, r.ihb, sr.session_id, {note_field},
                       CASE WHEN m.reading_id IS NOT NULL THEN 1 ELSE 0 END,
                       CASE WHEN i.reading_id IS NOT NULL THEN 1 ELSE 0 END,
                       COALESCE(i.movement_recorded, 1), COALESCE(i.heartbeat_recorded, 1)
                FROM readings r LEFT JOIN session_readings sr ON sr.reading_id = r.reading_id
                LEFT JOIN manual_readings m ON m.reading_id = r.reading_id
                LEFT JOIN imported_readings i ON i.reading_id = r.reading_id
                {note_join} ORDER BY r.datetime, r.reading_id"""
        ).fetchall()
        session_rows = connection.execute(
            """SELECT s.session_id, s.session_date, s.period, s.status, a.session_id IS NOT NULL, a.wake_time
               FROM sessions s LEFT JOIN automatic_sessions a ON a.session_id = s.session_id
               ORDER BY s.session_date, s.session_id"""
        ).fetchall()
        medication_rows = ()
        event_rows = ()
        if options.include_medications or options.include_events:
            medication_rows = connection.execute(
                """SELECT medication_id, name, strength, schedule, start_date, end_date, status, revision
                   FROM medications ORDER BY status, name COLLATE NOCASE, medication_id"""
            ).fetchall()
        if options.include_events:
            event_rows = connection.execute(
                """SELECT event_id, medication_id, event_date, reported_status, actual_time, notes, revision
                   FROM medication_events ORDER BY event_date, actual_time, event_id"""
            ).fetchall()

    readings = []
    for (timestamp, systolic, diastolic, pulse, movement, heartbeat, session_id, note, manual,
         imported, movement_recorded, heartbeat_recorded) in reading_rows:
        try:
            parsed = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError) as exc:
            raise ValueError("A saved measurement has an invalid timestamp.") from exc
        if parsed.strftime("%Y-%m-%d %H:%M:%S") != timestamp:
            raise ValueError("A saved measurement has an invalid timestamp.")
        if any(type(value) is not int for value in (systolic, diastolic, pulse, movement, heartbeat)):
            raise ValueError("A saved measurement has an invalid numeric value.")
        if not isinstance(note, str):
            raise ValueError("A measurement note is invalid.")
        if options.contains(parsed.date()):
            readings.append(ReportReading(
                parsed, systolic, diastolic, pulse, movement, heartbeat, session_id, note, bool(manual),
                bool(imported), bool(movement_recorded), bool(heartbeat_recorded),
            ))

    readings_by_session = {}
    for reading in readings:
        if reading.session_id is not None:
            readings_by_session.setdefault(reading.session_id, []).append(reading)
    sessions = []
    session_ids = set()
    for session_id, session_date, period, status, automatic, wake_time in session_rows:
        try:
            parsed = date.fromisoformat(session_date)
        except (TypeError, ValueError) as exc:
            raise ValueError("A saved session has an invalid date.") from exc
        if parsed.isoformat() != session_date or period not in ("morning", "evening") or status not in (
            "in_progress", "completed",
        ):
            raise ValueError("A saved session has invalid details.")
        session_ids.add(session_id)
        assigned = tuple(readings_by_session.get(session_id, ()))
        if options.contains(parsed) or assigned:
            sessions.append(ReportSession(session_id, parsed, period, status, assigned, bool(automatic), wake_time))
    if set(readings_by_session) - session_ids:
        raise sqlite3.IntegrityError("A measurement refers to a missing session.")

    medications = tuple(Medication(*row) for row in medication_rows)
    for medication in medications:
        validate_medication(MedicationInput(
            medication.name, medication.strength, medication.schedule,
            medication.start_date, medication.end_date, medication.status,
        ))
    by_id = {medication.medication_id: medication for medication in medications}
    events = []
    for row in event_rows:
        event = MedicationEvent(*row)
        validate_event(EventInput(event.event_date, event.reported_status, event.actual_time, event.notes))
        if event.medication_id not in by_id:
            raise sqlite3.IntegrityError("A medication event refers to a missing medication.")
        if options.contains(date.fromisoformat(event.event_date)):
            events.append(ReportEvent(event, by_id[event.medication_id].name))
    report = ReportData(
        options, datetime.now().astimezone(), patient, gp, targets, tuple(readings), tuple(sessions),
        medications if options.include_medications else (), tuple(events),
    )
    if options.assessment is not None:
        validate_report_assessment(options.assessment, report)
    return report
