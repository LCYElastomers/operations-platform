"""Anniversary-preserving next-review schedule (DOCCTRL-040).

Port of OperatorHub ``calculateNextSopReviewSchedule`` using exact calendar-day
intervals and America/Chicago completion dates. Never invents a frequency.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Literal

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


def calculate_next_review_schedule(
    *,
    previous_due_next: dt.date | None,
    review_frequency_days: int | None,
    completed_at: dt.datetime,
) -> NextReviewSchedule:
    completed_date = site_today(completed_at)
    freq = review_frequency_days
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
            next_due_date=add_calendar_days(completed_date, freq),
            intervals_advanced=1,
            mode="from_completion_date",
        )

    candidate = previous_due_next
    intervals = 0
    while True:
        candidate = add_calendar_days(candidate, freq)
        intervals += 1
        if candidate > completed_date:
            break
    return NextReviewSchedule(
        completed_date=completed_date,
        next_due_date=candidate,
        intervals_advanced=intervals,
        mode="anniversary_preserved",
    )
