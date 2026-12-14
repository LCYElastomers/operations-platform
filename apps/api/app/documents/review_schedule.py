"""Anniversary-preserving next-review schedule (DOCCTRL-040 / workbook fields).

Port of OperatorHub ``calculateNextSopReviewSchedule`` using exact calendar
intervals and America/Chicago completion dates. Supports day, month, and year
units without inventing a frequency.
"""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass
from typing import Literal

from app.documents.reference import ReviewFrequencyUnit
from app.safety.site_calendar import site_today

ScheduleMode = Literal[
    "anniversary_preserved",
    "from_completion_date",
    "unscheduled_invalid_frequency",
]


@dataclass(frozen=True)
class NextReviewSchedule:
    completed_date: dt.date
    next_due_date: dt.date | None
    intervals_advanced: int
    mode: ScheduleMode


def add_calendar_days(value: dt.date, days: int) -> dt.date:
    return value + dt.timedelta(days=days)


def add_calendar_months(value: dt.date, months: int) -> dt.date:
    """Advance by whole calendar months, clamping the day to the target month."""
    if months == 0:
        return value
    year = value.year + (value.month - 1 + months) // 12
    month = (value.month - 1 + months) % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return dt.date(year, month, min(value.day, last_day))


def add_calendar_years(value: dt.date, years: int) -> dt.date:
    return add_calendar_months(value, years * 12)


def advance_by_frequency(
    value: dt.date, interval: int, unit: ReviewFrequencyUnit | str
) -> dt.date:
    if unit == "months":
        return add_calendar_months(value, interval)
    if unit == "years":
        return add_calendar_years(value, interval)
    return add_calendar_days(value, interval)


def format_frequency_label(
    interval: int | None, unit: ReviewFrequencyUnit | str
) -> str:
    if interval is None or not isinstance(interval, int) or isinstance(interval, bool) or interval < 1:
        return "Not set"
    if unit == "years":
        if interval == 1:
            return "Annual"
        if interval == 2:
            return "Biennial"
        return f"Every {interval} years"
    if unit == "months":
        if interval == 1:
            return "Monthly"
        if interval == 3:
            return "Quarterly"
        if interval == 6:
            return "Semi-annual"
        return f"Every {interval} months"
    if interval == 1:
        return "Daily"
    if interval == 365:
        return "Every 365 days"
    return f"Every {interval} days"


def calculate_next_review_schedule(
    *,
    previous_due_next: dt.date | None,
    review_frequency_days: int | None,
    completed_at: dt.datetime,
    review_frequency_unit: ReviewFrequencyUnit | str = "days",
) -> NextReviewSchedule:
    completed_date = site_today(completed_at)
    freq = review_frequency_days
    unit = review_frequency_unit if review_frequency_unit in ("days", "months", "years") else "days"
    if not isinstance(freq, int) or isinstance(freq, bool) or freq <= 0:
        return NextReviewSchedule(
            completed_date=completed_date,
            next_due_date=None,
            intervals_advanced=0,
            mode="unscheduled_invalid_frequency",
        )

    if previous_due_next is None:
        return NextReviewSchedule(
            completed_date=completed_date,
            next_due_date=advance_by_frequency(completed_date, freq, unit),
            intervals_advanced=1,
            mode="from_completion_date",
        )

    candidate = previous_due_next
    intervals = 0
    while True:
        candidate = advance_by_frequency(candidate, freq, unit)
        intervals += 1
        if candidate > completed_date:
            break
    return NextReviewSchedule(
        completed_date=completed_date,
        next_due_date=candidate,
        intervals_advanced=intervals,
        mode="anniversary_preserved",
    )
