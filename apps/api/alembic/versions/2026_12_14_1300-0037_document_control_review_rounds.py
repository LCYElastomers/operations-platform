"""document control employee review rounds

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-14 13:00:00

Additive review rounds inside one document review cycle. Existing DOCCTRL-086
group and employee assignment rows are attached to round 1. Uniqueness moves
from review+assignee to round+assignee so a later round can snapshot the same
people again without rewriting the first pass. Does not import employees and
does not change review schedule columns.
"""

# Migration SQL is built from frozen constants only.
# ruff: noqa: S608

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | Sequence[str] | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
ROUNDS = "document_review_rounds"
GROUP_ASSIGNMENTS = "review_group_assignments"
EMPLOYEE_ASSIGNMENTS = "review_employee_assignments"
REVIEWS = "document_reviews"

ROUND_STATUSES = ("open", "closed")
ROUND_KINDS = ("initial", "follow_up")
MAX_NOTES = 5000


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _ck(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _optional_text(column: str) -> str:
    return (
        f"{column} IS NULL OR ("
        f"btrim({column}) <> '' AND char_length({column}) <= {MAX_NOTES})"
    )


def upgrade() -> None:
    op.create_table(
        ROUNDS,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("review_id", sa.BigInteger(), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'open'"), nullable=False),
        sa.Column("required", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("assignment_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("reused_from_round_id", sa.BigInteger(), nullable=True),
        sa.Column("general_findings", sa.Text(), nullable=True),
        sa.Column("operator_feedback_summary", sa.Text(), nullable=True),
        sa.Column("additional_notes", sa.Text(), nullable=True),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("updated_by", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{ROUNDS}")),
        sa.ForeignKeyConstraint(
            ["review_id"],
            [f"{DOCUMENTS}.{REVIEWS}.id"],
            name=op.f(f"fk_{ROUNDS}_review_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reused_from_round_id"],
            [f"{DOCUMENTS}.{ROUNDS}.id"],
            name=op.f(f"fk_{ROUNDS}_reused_from_round_id"),
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "review_id",
            "round_number",
            name=op.f(f"uq_{ROUNDS}_review_number"),
        ),
        _ck(ROUNDS, "round_number", "round_number >= 1"),
        _ck(ROUNDS, "kind", f"kind IN ({_in(ROUND_KINDS)})"),
        _ck(ROUNDS, "status", f"status IN ({_in(ROUND_STATUSES)})"),
        _ck(
            ROUNDS,
            "status_closed",
            "(status = 'open' AND closed_at IS NULL) OR "
            "(status = 'closed' AND closed_at IS NOT NULL)",
        ),
        _ck(ROUNDS, "general_findings", _optional_text("general_findings")),
        _ck(ROUNDS, "operator_feedback_summary", _optional_text("operator_feedback_summary")),
        _ck(ROUNDS, "additional_notes", _optional_text("additional_notes")),
        _ck(ROUNDS, "reviewer_notes", _optional_text("reviewer_notes")),
        _ck(ROUNDS, "created_by", "btrim(created_by) <> ''"),
        _ck(ROUNDS, "updated_by", "btrim(updated_by) <> ''"),
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{ROUNDS}_review_id"),
        ROUNDS,
        ["review_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{ROUNDS}_status"),
        ROUNDS,
        ["status"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"uq_{ROUNDS}_one_open"),
        ROUNDS,
        ["review_id"],
        unique=True,
        schema=DOCUMENTS,
        postgresql_where=sa.text("status = 'open'"),
    )

    op.add_column(
        GROUP_ASSIGNMENTS,
        sa.Column("round_id", sa.BigInteger(), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        EMPLOYEE_ASSIGNMENTS,
        sa.Column("round_id", sa.BigInteger(), nullable=True),
        schema=DOCUMENTS,
    )

    op.execute(
        sa.text(
            f"""
            INSERT INTO {DOCUMENTS}.{ROUNDS} (
                review_id, round_number, kind, status, required,
                assignment_date, due_date, closed_at,
                created_at, created_by, updated_at, updated_by
            )
            SELECT
                r.id,
                1,
                'initial',
                CASE WHEN r.status = 'completed' THEN 'closed' ELSE 'open' END,
                true,
                COALESCE(
                    (
                        SELECT MIN(g.assigned_at)::date
                        FROM {DOCUMENTS}.{GROUP_ASSIGNMENTS} g
                        WHERE g.review_id = r.id
                    ),
                    r.due_date
                ),
                r.due_date,
                CASE
                    WHEN r.status = 'completed' THEN COALESCE(r.completed_at, now())
                    ELSE NULL
                END,
                now(),
                r.created_by,
                now(),
                r.updated_by
            FROM {DOCUMENTS}.{REVIEWS} r
            WHERE EXISTS (
                SELECT 1 FROM {DOCUMENTS}.{GROUP_ASSIGNMENTS} g WHERE g.review_id = r.id
            )
            OR EXISTS (
                SELECT 1 FROM {DOCUMENTS}.{EMPLOYEE_ASSIGNMENTS} e WHERE e.review_id = r.id
            )
            """
        )
    )
    op.execute(
        sa.text(
            f"""
            UPDATE {DOCUMENTS}.{GROUP_ASSIGNMENTS} g
            SET round_id = rnd.id
            FROM {DOCUMENTS}.{ROUNDS} rnd
            WHERE rnd.review_id = g.review_id AND rnd.round_number = 1
            """
        )
    )
    op.execute(
        sa.text(
            f"""
            UPDATE {DOCUMENTS}.{EMPLOYEE_ASSIGNMENTS} e
            SET round_id = rnd.id
            FROM {DOCUMENTS}.{ROUNDS} rnd
            WHERE rnd.review_id = e.review_id AND rnd.round_number = 1
            """
        )
    )
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM {DOCUMENTS}.{GROUP_ASSIGNMENTS} WHERE round_id IS NULL
                ) OR EXISTS (
                    SELECT 1 FROM {DOCUMENTS}.{EMPLOYEE_ASSIGNMENTS} WHERE round_id IS NULL
                ) THEN
                    RAISE EXCEPTION
                        'Review assignments were not attached to a review round';
                END IF;
            END
            $$
            """
        )
    )

    op.alter_column(GROUP_ASSIGNMENTS, "round_id", nullable=False, schema=DOCUMENTS)
    op.alter_column(EMPLOYEE_ASSIGNMENTS, "round_id", nullable=False, schema=DOCUMENTS)
    op.create_foreign_key(
        op.f(f"fk_{GROUP_ASSIGNMENTS}_round_id"),
        GROUP_ASSIGNMENTS,
        ROUNDS,
        ["round_id"],
        ["id"],
        source_schema=DOCUMENTS,
        referent_schema=DOCUMENTS,
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        op.f(f"fk_{EMPLOYEE_ASSIGNMENTS}_round_id"),
        EMPLOYEE_ASSIGNMENTS,
        ROUNDS,
        ["round_id"],
        ["id"],
        source_schema=DOCUMENTS,
        referent_schema=DOCUMENTS,
        ondelete="CASCADE",
    )
    op.create_index(
        op.f(f"ix_{GROUP_ASSIGNMENTS}_round_id"),
        GROUP_ASSIGNMENTS,
        ["round_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{EMPLOYEE_ASSIGNMENTS}_round_id"),
        EMPLOYEE_ASSIGNMENTS,
        ["round_id"],
        schema=DOCUMENTS,
    )

    op.drop_constraint(
        op.f(f"uq_{GROUP_ASSIGNMENTS}_review_group"),
        GROUP_ASSIGNMENTS,
        schema=DOCUMENTS,
        type_="unique",
    )
    op.drop_constraint(
        op.f(f"uq_{EMPLOYEE_ASSIGNMENTS}_review_employee"),
        EMPLOYEE_ASSIGNMENTS,
        schema=DOCUMENTS,
        type_="unique",
    )
    op.create_unique_constraint(
        op.f(f"uq_{GROUP_ASSIGNMENTS}_round_group"),
        GROUP_ASSIGNMENTS,
        ["round_id", "group_id"],
        schema=DOCUMENTS,
    )
    op.create_unique_constraint(
        op.f(f"uq_{EMPLOYEE_ASSIGNMENTS}_round_employee"),
        EMPLOYEE_ASSIGNMENTS,
        ["round_id", "employee_id"],
        schema=DOCUMENTS,
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM {DOCUMENTS}.{ROUNDS}) THEN
                    RAISE EXCEPTION 'Cannot downgrade: document review rounds exist';
                END IF;
            END
            $$
            """
        )
    )
    op.drop_constraint(
        op.f(f"uq_{EMPLOYEE_ASSIGNMENTS}_round_employee"),
        EMPLOYEE_ASSIGNMENTS,
        schema=DOCUMENTS,
        type_="unique",
    )
    op.drop_constraint(
        op.f(f"uq_{GROUP_ASSIGNMENTS}_round_group"),
        GROUP_ASSIGNMENTS,
        schema=DOCUMENTS,
        type_="unique",
    )
    op.create_unique_constraint(
        op.f(f"uq_{GROUP_ASSIGNMENTS}_review_group"),
        GROUP_ASSIGNMENTS,
        ["review_id", "group_id"],
        schema=DOCUMENTS,
    )
    op.create_unique_constraint(
        op.f(f"uq_{EMPLOYEE_ASSIGNMENTS}_review_employee"),
        EMPLOYEE_ASSIGNMENTS,
        ["review_id", "employee_id"],
        schema=DOCUMENTS,
    )
    op.drop_index(
        op.f(f"ix_{EMPLOYEE_ASSIGNMENTS}_round_id"),
        table_name=EMPLOYEE_ASSIGNMENTS,
        schema=DOCUMENTS,
    )
    op.drop_index(
        op.f(f"ix_{GROUP_ASSIGNMENTS}_round_id"),
        table_name=GROUP_ASSIGNMENTS,
        schema=DOCUMENTS,
    )
    op.drop_constraint(
        op.f(f"fk_{EMPLOYEE_ASSIGNMENTS}_round_id"),
        EMPLOYEE_ASSIGNMENTS,
        schema=DOCUMENTS,
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f(f"fk_{GROUP_ASSIGNMENTS}_round_id"),
        GROUP_ASSIGNMENTS,
        schema=DOCUMENTS,
        type_="foreignkey",
    )
    op.drop_column(EMPLOYEE_ASSIGNMENTS, "round_id", schema=DOCUMENTS)
    op.drop_column(GROUP_ASSIGNMENTS, "round_id", schema=DOCUMENTS)
    op.drop_index(op.f(f"uq_{ROUNDS}_one_open"), table_name=ROUNDS, schema=DOCUMENTS)
    op.drop_index(op.f(f"ix_{ROUNDS}_status"), table_name=ROUNDS, schema=DOCUMENTS)
    op.drop_index(op.f(f"ix_{ROUNDS}_review_id"), table_name=ROUNDS, schema=DOCUMENTS)
    op.drop_table(ROUNDS, schema=DOCUMENTS)
