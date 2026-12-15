"""document control generated emails and verification

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-15 19:00:00

Additive:
- Expand email_origin to include generated
- email_verified flag (syntax != mailbox existence)
- skipped_unverified_email notification status

Does not send email. Does not change OperatorHub / Safety / Quality.
"""

# ruff: noqa: S608, E501

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | Sequence[str] | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
EMPLOYEES = "review_employees"
ASSIGNMENTS = "review_employee_assignments"

EMAIL_ORIGINS = ("operatorhub", "manual", "generated")
NOTIFICATION_STATUSES = (
    "not_requested",
    "queued",
    "skipped_no_email",
    "skipped_unverified_email",
    "skipped_inactive",
    "skipped_invalid_link",
    "failed",
    "notified",
)


def _in(values: Sequence[str]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.drop_constraint(
        "ck_review_employees_email_origin",
        EMPLOYEES,
        schema=DOCUMENTS,
        type_="check",
    )
    op.create_check_constraint(
        "ck_review_employees_email_origin",
        EMPLOYEES,
        f"email_origin IS NULL OR email_origin IN {_in(EMAIL_ORIGINS)}",
        schema=DOCUMENTS,
    )

    op.add_column(
        EMPLOYEES,
        sa.Column(
            "email_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        "ck_review_employees_email_verified_requires_email",
        EMPLOYEES,
        "(email_verified = false) OR (email IS NOT NULL)",
        schema=DOCUMENTS,
    )

    op.drop_constraint(
        "ck_review_employee_assignments_notification_status",
        ASSIGNMENTS,
        schema=DOCUMENTS,
        type_="check",
    )
    op.create_check_constraint(
        "ck_review_employee_assignments_notification_status",
        ASSIGNMENTS,
        f"notification_status IN {_in(NOTIFICATION_STATUSES)}",
        schema=DOCUMENTS,
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_review_employee_assignments_notification_status",
        ASSIGNMENTS,
        schema=DOCUMENTS,
        type_="check",
    )
    op.create_check_constraint(
        "ck_review_employee_assignments_notification_status",
        ASSIGNMENTS,
        "notification_status IN ("
        "'not_requested', 'queued', 'skipped_no_email', 'skipped_inactive', "
        "'skipped_invalid_link', 'failed', 'notified')",
        schema=DOCUMENTS,
    )

    # Clear generated origins before restoring the narrower check.
    op.execute(
        sa.text(
            f"UPDATE {DOCUMENTS}.{EMPLOYEES} "
            "SET email = NULL, email_origin = NULL, email_verified = false "
            "WHERE email_origin = 'generated'"
        )
    )
    op.execute(
        sa.text(
            f"UPDATE {DOCUMENTS}.{ASSIGNMENTS} "
            "SET notification_status = 'skipped_no_email' "
            "WHERE notification_status = 'skipped_unverified_email'"
        )
    )

    op.drop_constraint(
        "ck_review_employees_email_verified_requires_email",
        EMPLOYEES,
        schema=DOCUMENTS,
        type_="check",
    )
    op.drop_column(EMPLOYEES, "email_verified", schema=DOCUMENTS)

    op.drop_constraint(
        "ck_review_employees_email_origin",
        EMPLOYEES,
        schema=DOCUMENTS,
        type_="check",
    )
    op.create_check_constraint(
        "ck_review_employees_email_origin",
        EMPLOYEES,
        "email_origin IS NULL OR email_origin IN ('operatorhub', 'manual')",
        schema=DOCUMENTS,
    )
