"""Generate visual DEV packet samples for inspection (5/20/40 + long title)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from app.documents.production_review_pdf import (
    ProductionFormContext,
    make_assignee_row,
    render_production_review_forms,
)

OUT = Path(__file__).resolve().parent / "production_packet_visual"
OUT.mkdir(parents=True, exist_ok=True)


def assignees(count: int):
    shifts = ["A", "B", "C", "D"]
    functions = ["Finishing", "Reaction", "Utilities", "Packaging"]
    rows = []
    for i in range(count):
        rows.append(
            make_assignee_row(
                shift=shifts[i % 4],
                full_name=f"{functions[i % 4]}{i:02d}, Pat",
                employee_number=f"V{i:04d}",
                employee_id=i + 1,
                first_name="Pat",
                last_name=f"{functions[i % 4]}{i:02d}",
            )
        )
    return tuple(rows)


def main() -> None:
    long_title = (
        "VERY LONG PRODUCTION PROCEDURE TITLE FOR FINISHING LINE AND REACTION "
        "AREA NORMAL AND ABNORMAL OPERATIONS WITH EXTENDED QUALITY CHECKPOINTS"
    )
    cases = [
        ("sample_5_reviewers.pdf", 5, "SOLVENT PURIFICATION T-7511 NORMAL OPERATION", "B", 1),
        ("sample_20_reviewers.pdf", 20, "STYRENE PURIFICATION NORMAL OPERATION", "C", 0),
        ("sample_40_reviewers.pdf", 40, "REACTION NORMAL OPERATION", "A", 0),
        ("sample_long_title_extra_feedback.pdf", 8, long_title, None, 2),
    ]
    for name, count, title, revision, extra in cases:
        result = render_production_review_forms(
            ProductionFormContext(
                document_number=f"SOP-VIS-{count}",
                document_title=title,
                revision=revision,
                date_issued=dt.date(2026, 12, 15),
                date_due=dt.date(2026, 12, 29),
                round_number=1,
                assignees=assignees(count),
                extra_feedback_pages=extra,
                coordinator_name="Bobby Fitzgerald",
                assigned_groups=("A Finishing (A_FINISHING)", "All B Shift"),
                register_due_date=dt.date(2027, 5, 24),
            )
        )
        path = OUT / name
        path.write_bytes(result.body)
        print(name, "pages", result.page_count, "bytes", len(result.body), "->", path)


if __name__ == "__main__":
    main()
