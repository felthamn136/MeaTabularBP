"""Time ranges and aggregation for the dashboard charts."""

import calendar
import math
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from itertools import groupby


@dataclass(frozen=True)
class PressurePoint:
    timestamp: datetime
    systolic: float
    diastolic: float
    first_date: date
    last_date: date
    reading_count: int


@dataclass(frozen=True)
class PulsePoint:
    timestamp: datetime
    bpm: float


@dataclass(frozen=True)
class RawPoint:
    timestamp: datetime
    systolic: float
    diastolic: float
    bpm: float


@dataclass(frozen=True)
class ChartData:
    start: date
    end: date
    scale: str
    pressure: tuple
    pulse: tuple
    total: int
    reading_count: int
    raw: tuple
    daily_averages: bool = False


def month_index(value):
    return (value.year - 1) * 12 + value.month - 1


def month_from_index(index):
    return date(index // 12 + 1, index % 12 + 1, 1)


def chart_range(period, today, custom_range=None):
    if period in ("1 day", "24 Hrs"):
        return today, today, "hour"
    if period == "7 Days":
        return today - timedelta(days=6), today, "day"
    if period == "30 Days":
        return today - timedelta(days=29), today, "day"
    if period == "All Readings":
        return month_from_index(max(0, month_index(today) - 11)), today, "month"
    if period == "Custom" and custom_range is not None:
        start, end = custom_range
        if start > end:
            raise ValueError("The From date must be on or before the To date.")
        days = (end - start).days + 1
        return start, end, "hour" if days == 1 else "day" if days <= 7 else "week" if days <= 30 else "month"
    raise ValueError("Choose a valid chart date range.")


def bucket_bounds(timestamp, start, end, scale):
    day = timestamp.date()
    if scale == "hour":
        first = timestamp.replace(minute=0, second=0, microsecond=0)
        return first, first.replace(minute=59, second=59, microsecond=999999)
    if scale == "day":
        first = last = day
    elif scale == "week":
        first = start + timedelta(days=((day - start).days // 7) * 7)
        last = date.fromordinal(min(first.toordinal() + 6, end.toordinal()))
    else:
        first = max(start, day.replace(day=1))
        last = min(end, day.replace(day=calendar.monthrange(day.year, day.month)[1]))
    return datetime.combine(first, time.min), datetime.combine(last, time.max)


def average_points(timestamp, readings):
    count = len(readings)
    return (
        PressurePoint(
            timestamp,
            sum(reading.systolic for reading in readings) / count,
            sum(reading.diastolic for reading in readings) / count,
            min(reading.timestamp.date() for reading in readings),
            max(reading.timestamp.date() for reading in readings),
            count,
        ),
        PulsePoint(timestamp, sum(reading.bpm for reading in readings) / count),
    )


def build_chart_data(rows, period, custom_range=None, today=None):
    start, end, scale = chart_range(period, today or date.today(), custom_range)
    groups = {}
    raw = []
    for row in rows:
        timestamp = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
        systolic, diastolic, bpm = (float(value) for value in row[1:4])
        if not all(math.isfinite(value) for value in (systolic, diastolic, bpm)):
            raise ValueError("A reading contains a non-finite chart value.")
        if not start <= timestamp.date() <= end:
            continue
        first, last = bucket_bounds(timestamp, start, end, scale)
        reading = RawPoint(timestamp, systolic, diastolic, bpm)
        groups.setdefault((first, last), []).append(reading)
        raw.append(reading)

    pressure = []
    pulse = []
    for (first, last), readings in sorted(groups.items()):
        timestamp = first + (last - first) / 2
        pressure_point, pulse_point = average_points(timestamp, readings)
        pressure.append(pressure_point)
        pulse.append(pulse_point)
    return ChartData(
        start, end, scale, tuple(pressure), tuple(pulse), len(rows), len(raw),
        tuple(sorted(raw, key=lambda reading: reading.timestamp)),
        period == "30 Days",
    )


def daily_average_data(data):
    points = [
        average_points(datetime.combine(day, time(12)), tuple(readings))
        for day, readings in groupby(data.raw, key=lambda reading: reading.timestamp.date())
    ]
    return replace(
        data, scale="day", pressure=tuple(point[0] for point in points),
        pulse=tuple(point[1] for point in points), daily_averages=True,
    )


def bucket_index(timestamp, start, scale):
    days = (timestamp.date() - start).days
    if scale == "hour":
        return days * 24 + timestamp.hour
    if scale == "day":
        return days
    if scale == "week":
        return days // 7
    return month_index(timestamp.date()) - month_index(start)


def build_trend_points(data):
    buckets = {}
    for reading in data.raw:
        index = bucket_index(reading.timestamp, data.start, data.scale)
        buckets.setdefault(index, []).append(reading)
    pressure = []
    pulse = []
    for point in data.pressure:
        index = bucket_index(point.timestamp, data.start, data.scale)
        readings = [
            reading for neighbour in (index - 1, index, index + 1)
            for reading in buckets.get(neighbour, ())
        ]
        pressure_point, pulse_point = average_points(point.timestamp, readings)
        pressure.append(pressure_point)
        pulse.append(pulse_point)
    return tuple(pressure), tuple(pulse)


def date_axis_ticks(start, end):
    days = end.toordinal() - start.toordinal() + 1
    if days == 1:
        return tuple(
            (datetime.combine(start, time(hour)), f"{hour:02d}:00")
            for hour in range(0, 24, 4)
        ) + ((datetime.combine(end, time.max), "24:00"),)
    if days <= 7:
        return tuple(
            (datetime.combine(date.fromordinal(ordinal), time(12)), date.fromordinal(ordinal).strftime("%d/%m"))
            for ordinal in range(start.toordinal(), end.toordinal() + 1)
        )
    if days <= 30:
        offsets = [0] + list(range(4, days, 5))
        if offsets[-1] != days - 1:
            offsets.append(days - 1)
        return tuple(
            (datetime.combine(day, time(12)), day.strftime("%d/%m"))
            for day in (date.fromordinal(start.toordinal() + offset) for offset in offsets)
        )
    first, last = month_index(start), month_index(end)
    step = max(1, (last - first + 5) // 6)
    indexes = list(range(first, last + 1, step))
    if indexes[-1] != last:
        indexes.append(last)
    ticks = []
    for index in indexes:
        month = month_from_index(index)
        tick_day = max(month, start)
        ticks.append((datetime.combine(tick_day, time.min), month.strftime("%b %Y")))
    return tuple(ticks)


def chart_ticks(data):
    days = data.end.toordinal() - data.start.toordinal() + 1
    if days == 1:
        return tuple(
            (datetime.combine(data.start, time(hour)), f"{hour:02d}:00")
            for hour in range(24)
        ) + ((datetime.combine(data.end, time.max), "24:00"),)
    if days == 7:
        return tuple(
            (datetime.combine(day, time(hour)), f"{calendar.day_abbr[day.weekday()]} {period}")
            for day in (
                date.fromordinal(ordinal)
                for ordinal in range(data.start.toordinal(), data.end.toordinal() + 1)
            )
            for hour, period in ((6, "AM"), (18, "PM"))
        )
    if days == 30:
        return tuple(
            (datetime.combine(date.fromordinal(data.start.toordinal() + offset), time(12)), f"Day {offset + 1}")
            for offset in range(30)
        )
    return date_axis_ticks(data.start, data.end)


def fit_axis_ticks(ticks, position, measure, gap=8):
    if len(ticks) < 2:
        return ticks
    bounds = []
    for timestamp, label in ticks:
        center = position(timestamp, label)
        half_width = measure(label) / 2
        bounds.append((center - half_width, center + half_width))
    selected = [ticks[0]]
    previous_right = bounds[0][1]
    last_left = bounds[-1][0]
    if previous_right + gap > last_left:
        return tuple(selected)
    for tick, (left, right) in zip(ticks[1:-1], bounds[1:-1]):
        if left >= previous_right + gap and right + gap <= last_left:
            selected.append(tick)
            previous_right = right
    selected.append(ticks[-1])
    return tuple(selected)


def value_axis_ticks(values, intervals):
    if not values:
        lower, upper = 0, 100
    else:
        lower = math.floor(min(values)) - 5
        upper = math.ceil(max(values)) + 5
    minimum_step = max(1, (upper - lower + intervals - 1) // intervals)
    magnitude = 10 ** (len(str(minimum_step)) - 1)
    step = next(factor * magnitude for factor in (1, 2, 5, 10) if factor * magnitude >= minimum_step)
    low = (lower // step) * step
    high = -((-upper) // step) * step
    return tuple(range(low, high + 1, step))
