"""Unit tests for override-aware monthly rebuild merging."""

from collections import Counter

from app.safety.records.aggregation import (
    DERIVED_SECTIONS,
    TOTALS,
    _Categories,
    _Category,
    _final_month_values,
)


def _cats(*rows: tuple[int, str, str]) -> _Categories:
    return _Categories(
        [
            _Category(id=i, section=section, code=code, area_id=None, active=True)
            for i, section, code in rows
        ]
    )


def test_totals_always_follow_new_counts() -> None:
    categories = _cats((1, TOTALS, "incident"), (2, "incident_classification", "fire"))
    final = _final_month_values(
        categories,
        new_counts=Counter({1: 3, 2: 1}),
        stored={1: 9, 2: 9},
        previous={1: 2, 2: 1},
        replace_all=False,
    )
    assert final[1] == 3  # totals overwritten
    assert final[2] == 9  # manual override kept


def test_tracking_cell_updates_when_still_aligned() -> None:
    categories = _cats((2, "incident_classification", "fire"))
    final = _final_month_values(
        categories,
        new_counts=Counter({2: 2}),
        stored={2: 1},
        previous={2: 1},
        replace_all=False,
    )
    assert final[2] == 2


def test_unreported_cell_is_seeded() -> None:
    categories = _cats((2, "incident_classification", "fire"))
    final = _final_month_values(
        categories,
        new_counts=Counter({2: 1}),
        stored={},
        previous={},
        replace_all=False,
    )
    assert final[2] == 1


def test_replace_all_overwrites_overrides() -> None:
    categories = _cats((2, "incident_classification", "fire"))
    final = _final_month_values(
        categories,
        new_counts=Counter({2: 1}),
        stored={2: 9},
        previous={2: 1},
        replace_all=True,
    )
    assert final[2] == 1
    assert DERIVED_SECTIONS == (TOTALS,)
