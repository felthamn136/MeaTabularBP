"""Temporary, patient-selected home-monitoring assessment."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Optional

from .date_picker import format_custom_date
from .schema import connect_database


@dataclass(frozen=True)
class AssessmentReading:
    timestamp: datetime
    systolic: int
    diastolic: int
    pulse: int
    session_id: Optional[int]
    session_date: Optional[date]
    session_period: Optional[str]
    session_status: Optional[str]
    automatic: bool = False

    @property
    def assessment_day(self):
        return self.session_date if self.automatic else self.timestamp.date()


@dataclass(frozen=True)
class HomeAssessment:
    start: date
    end: date
    candidates: tuple
    selected: frozenset
    reviewed_at: datetime

    def disposition(self, reading):
        if reading.timestamp not in self.selected:
            return "Not selected"
        if reading.assessment_day == self.start:
            return "Excluded: day 1"
        return "Included"

    @property
    def included(self):
        return tuple(reading for reading in self.candidates if self.disposition(reading) == "Included")

    @property
    def average(self):
        readings = self.included
        if not readings:
            return None
        count = len(readings)
        return tuple(
            (2 * sum(getattr(reading, field) for reading in readings) + count) // (2 * count)
            for field in ("systolic", "diastolic")
        )


def assessment_session_label(reading):
    if reading.session_id is None:
        return "Not assigned"
    return f"#{reading.session_id} {format_custom_date(reading.session_date)} {reading.session_period.title()}"


def validate_period(start, end):
    if not isinstance(start, date) or not isinstance(end, date) or start > end:
        raise ValueError("Choose a valid assessment period.")
    if (end - start).days >= 366:
        raise ValueError("The assessment period cannot exceed 366 days.")


def load_assessment_readings(database, start, end):
    validate_period(start, end)
    if not database.is_file():
        raise FileNotFoundError("No readings database was found.")
    with closing(connect_database(database, read_only=True)) as connection:
        rows = connection.execute(
            """SELECT r.datetime, r.sys, r.dia, r.bpm, sr.session_id,
                      s.session_date, s.period, s.status, a.session_id IS NOT NULL
               FROM readings r
               LEFT JOIN session_readings sr ON sr.reading_id = r.reading_id
               LEFT JOIN sessions s ON s.session_id = sr.session_id
               LEFT JOIN automatic_sessions a ON a.session_id = s.session_id
                   AND r.datetime >= s.session_date || ' ' || a.wake_time || ':00'
                   AND r.datetime < datetime(s.session_date || ' ' || a.wake_time || ':00', '+1 day')
               WHERE (a.session_id IS NOT NULL AND s.session_date BETWEEN ? AND ?)
                  OR (a.session_id IS NULL AND r.datetime >= ? AND r.datetime <= ?)
               ORDER BY r.datetime""",
            (start.isoformat(), end.isoformat(), f"{start.isoformat()} 00:00:00", f"{end.isoformat()} 23:59:59"),
        ).fetchall()
    result = []
    for timestamp, systolic, diastolic, pulse, session_id, session_date, period, status, automatic in rows:
        try:
            parsed = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
            if parsed.strftime("%Y-%m-%d %H:%M:%S") != timestamp:
                raise ValueError
            parsed_date = date.fromisoformat(session_date) if session_date is not None else None
        except (TypeError, ValueError) as exc:
            raise ValueError("A measurement or session has an invalid date or time.") from exc
        if any(type(value) is not int for value in (systolic, diastolic, pulse)):
            raise ValueError("A measurement has an invalid numeric value.")
        if session_id is not None and (
            parsed_date is None or period not in ("morning", "evening") or status not in ("in_progress", "completed")
        ):
            raise sqlite3.IntegrityError("A measurement has an invalid session assignment.")
        result.append(AssessmentReading(parsed, systolic, diastolic, pulse, session_id, parsed_date, period, status, bool(automatic)))
    return tuple(result)


def build_assessment(start, end, candidates, selected):
    validate_period(start, end)
    candidates = tuple(candidates)
    selected = frozenset(selected)
    timestamps = [reading.timestamp for reading in candidates]
    if len(set(timestamps)) != len(timestamps) or any(
        not start <= reading.assessment_day <= end for reading in candidates
    ):
        raise ValueError("The assessment readings do not match the selected period.")
    if not selected:
        raise ValueError("Confirm at least one reading for the assessment.")
    if not selected.issubset(timestamps):
        raise ValueError("An assessment reading is no longer available. Reload the period.")
    if any(
        reading.systolic <= 0 or reading.diastolic <= 0
        for reading in candidates if reading.timestamp in selected
    ):
        raise ValueError("A selected reading has a non-positive blood pressure. Review the selection.")
    return HomeAssessment(start, end, candidates, selected, datetime.now().astimezone())


def assessment_warnings(assessment):
    selected = [reading for reading in assessment.candidates if reading.timestamp in assessment.selected]
    days = (assessment.end - assessment.start).days + 1
    warnings = []
    if days < 4:
        warnings.append("The selected period is shorter than 4 days; NICE recommends at least 4 days.")
    if days < 7:
        warnings.append("The selected period is shorter than the 7 days ideally recommended by NICE.")
    if len({reading.assessment_day for reading in selected}) < 4:
        warnings.append("Fewer than 4 dates have confirmed readings, including day 1.")
    for offset in range(days):
        day = assessment.start + timedelta(days=offset)
        day_readings = [reading for reading in selected if reading.assessment_day == day]
        day_label = format_custom_date(day)
        if not day_readings:
            warnings.append(f"{day_label}: no readings confirmed for this assessment.")
            continue
        if any(reading.session_id is None for reading in day_readings):
            warnings.append(f"{day_label}: some confirmed readings have no assigned session.")
        if any(not reading.automatic and reading.session_id is not None and reading.session_date != day for reading in day_readings):
            warnings.append(f"{day_label}: some session dates differ from their measurement dates.")
        for period in ("morning", "evening"):
            groups = {}
            for reading in day_readings:
                if reading.session_date == day and reading.session_period == period:
                    groups.setdefault(reading.session_id, []).append(reading.timestamp)
            if not groups:
                article = "a" if period == "morning" else "an"
                warnings.append(f"{day_label}: no confirmed readings in {article} {period} session.")
                continue
            if any(len(group) < 2 for group in groups.values()):
                warnings.append(f"{day_label}: a {period} session has fewer than two confirmed readings.")
            for timestamps in groups.values():
                times = sorted(timestamps)
                if any((second - first).total_seconds() < 60 for first, second in zip(times, times[1:])):
                    warnings.append(f"{day_label}: consecutive {period} readings are less than one minute apart.")
                    break
    warnings.append(
        "Seated position, usual waking hours, device accuracy and device flags have not been verified. "
        "Session labels may be automatic or patient-selected; timestamps depend on the monitor or patient."
    )
    return tuple(warnings)


def report_assessment_readings(assessment, report):
    sessions = {session.session_id: session for session in report.sessions}
    result = []
    for reading in report.readings:
        session = sessions.get(reading.session_id)
        if reading.session_id is not None and session is None:
            raise sqlite3.IntegrityError("An assessment reading refers to a missing session.")
        automatic = False
        if session is not None and session.automatic:
            if session.wake_time is None:
                raise ValueError("An automatic session is missing its wake time.")
            wake = datetime.combine(session.session_date, time.fromisoformat(session.wake_time))
            automatic = wake <= reading.timestamp < wake + timedelta(days=1)
        candidate = AssessmentReading(
            reading.timestamp, reading.systolic, reading.diastolic, reading.pulse, reading.session_id,
            session.session_date if session else None, session.period if session else None,
            session.status if session else None, automatic,
        )
        if assessment.start <= candidate.assessment_day <= assessment.end:
            result.append(candidate)
    return tuple(result)


def validate_report_assessment(assessment, report):
    if report.options.start > assessment.start or report.options.end < assessment.end:
        raise ValueError("The report period must include the complete assessment period, including day 1.")
    if any(not report.options.start <= reading.timestamp.date() <= report.options.end for reading in assessment.candidates):
        raise ValueError("Extend the report period to include the calendar dates of all overnight assessment readings.")
    if report_assessment_readings(assessment, report) != assessment.candidates:
        raise ValueError("Readings or sessions changed since assessment review. Reload and review the assessment.")
