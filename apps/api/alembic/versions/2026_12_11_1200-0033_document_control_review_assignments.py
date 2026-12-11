"""document control review group assignments

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-11 12:00:00

DOCCTRL-086: additive review group assignments and frozen employee assignment
rows with Pending / Completed / Excused statuses. Does not change the single
platform-user reviewer workflow owner. Does not import employees.
"""

# Migration SQL is built from frozen constants only.
# ruff: noqa: S608

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | Sequence[str] | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
GROUP_ASSIGNMENTS = "review_group_assignments"
EMPLOYEE_ASSIGNMENTS = "review_employee_assignments"

ASSIGNMENT_STATUSES = ("pending", "completed", "excused")
SHIFTS = ("A", "B", "C", "D")
FUNCTIONS = ("FINISHING", "REACTION", "SUPERVISOR")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _ck(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    op.create_table(
        GROUP_ASSIGNMENTS,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("review_id", sa.BigInteger(), nullable=False),
        sa.Column("group_id", sa.BigInteger(), nullable=False),
        sa.Column("group_code", sa.Text(), nullable=False),
        sa.Column("group_name", sa.Text(), nullable=False),
        sa.Column("shift", sa.Text(), nullable=False),
        sa.Column("function", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("assigned_by", sa.Text(), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_by", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{GROUP_ASSIGNMENTS}")),
        sa.ForeignKeyConstraint(
            ["review_id"],
            [f"{DOCUMENTS}.document_reviews.id"],
            name=op.f(f"fk_{GROUP_ASSIGNMENTS}_review_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            [f"{DOCUMENTS}.review_groups.id"],
            name=op.f(f"fk_{GROUP_ASSIGNMENTS}_group_id"),
        ),
        sa.UniqueConstraint(
            "review_id",
            "group_id",
            name=op.f(f"uq_{GROUP_ASSIGNMENTS}_review_group"),
        ),
        _ck(GROUP_ASSIGNMENTS, "group_code", "btrim(group_code) <> ''"),
        _ck(GROUP_ASSIGNMENTS, "group_name", "btrim(group_name) <> ''"),
        _ck(GROUP_ASSIGNMENTS, "shift", f"shift IN ({_in(SHIFTS)})"),
        _ck(GROUP_ASSIGNMENTS, "function", f"function IN ({_in(FUNCTIONS)})"),
        _ck(
            GROUP_ASSIGNMENTS,
            "active_removed",
            "(active = true AND removed_at IS NULL AND removed_by IS NULL) "
            "OR (active = false AND removed_at IS NOT NULL)",
        ),
        _ck(GROUP_ASSIGNMENTS, "assigned_by", "btrim(assigned_by) <> ''"),
        _ck(GROUP_ASSIGNMENTS, "created_by", "btrim(created_by) <> ''"),
        _ck(GROUP_ASSIGNMENTS, "updated_by", "btrim(updated_by) <> ''"),
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{GROUP_ASSIGNMENTS}_review_id"),
        GROUP_ASSIGNMENTS,
        ["review_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{GROUP_ASSIGNMENTS}_group_id"),
        GROUP_ASSIGNMENTS,
        ["group_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{GROUP_ASSIGNMENTS}_active"),
        GROUP_ASSIGNMENTS,
        ["active"],
        schema=DOCUMENTS,
    )

    op.create_table(
        EMPLOYEE_ASSIGNMENTS,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("review_id", sa.BigInteger(), nullable=False),
        sa.Column("group_assignment_id", sa.BigInteger(), nullable=True),
        sa.Column("source_group_id", sa.BigInteger(), nullable=True),
        sa.Column("employee_id", sa.BigInteger(), nullable=False),
        sa.Column("employee_public_id", sa.Uuid(), nullable=False),
        sa.Column("employee_number", sa.Text(), nullable=True),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("employment_organization", sa.Text(), nullable=True),
        sa.Column("source_system", sa.Text(), nullable=False),
        sa.Column("shift", sa.Text(), nullable=True),
        sa.Column("functional_area", sa.Text(), nullable=True),
        sa.Column("group_code", sa.Text(), nullable=True),
        sa.Column("group_name", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.Text(),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("excused_reason", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status_changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("status_changed_by", sa.Text(), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{EMPLOYEE_ASSIGNMENTS}")),
        sa.ForeignKeyConstraint(
            ["review_id"],
            [f"{DOCUMENTS}.document_reviews.id"],
            name=op.f(f"fk_{EMPLOYEE_ASSIGNMENTS}_review_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["group_assignment_id"],
            [f"{DOCUMENTS}.{GROUP_ASSIGNMENTS}.id"],
            name=op.f(f"fk_{EMPLOYEE_ASSIGNMENTS}_group_assignment_id"),
        ),
        sa.ForeignKeyConstraint(
            ["source_group_id"],
            [f"{DOCUMENTS}.review_groups.id"],
            name=op.f(f"fk_{EMPLOYEE_ASSIGNMENTS}_source_group_id"),
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            [f"{DOCUMENTS}.review_employees.id"],
            name=op.f(f"fk_{EMPLOYEE_ASSIGNMENTS}_employee_id"),
        ),
        sa.UniqueConstraint(
            "review_id",
            "employee_id",
            name=op.f(f"uq_{EMPLOYEE_ASSIGNMENTS}_review_employee"),
        ),
        _ck(EMPLOYEE_ASSIGNMENTS, "full_name", "btrim(full_name) <> ''"),
        _ck(EMPLOYEE_ASSIGNMENTS, "source_system", "btrim(source_system) <> ''"),
        _ck(
            EMPLOYEE_ASSIGNMENTS,
            "status",
            f"status IN ({_in(ASSIGNMENT_STATUSES)})",
        ),
        _ck(
            EMPLOYEE_ASSIGNMENTS,
            "excused_reason",
            "excused_reason IS NULL OR btrim(excused_reason) <> ''",
        ),
        _ck(
            EMPLOYEE_ASSIGNMENTS,
            "status_excused",
            "(status = 'excused' AND excused_reason IS NOT NULL) "
            "OR (status <> 'excused' AND excused_reason IS NULL)",
        ),
        _ck(
            EMPLOYEE_ASSIGNMENTS,
            "status_completed",
            "(status = 'completed' AND completed_at IS NOT NULL) "
            "OR (status <> 'completed' AND completed_at IS NULL)",
        ),
        _ck(EMPLOYEE_ASSIGNMENTS, "status_changed_by", "btrim(status_changed_by) <> ''"),
        _ck(EMPLOYEE_ASSIGNMENTS, "created_by", "btrim(created_by) <> ''"),
        _ck(EMPLOYEE_ASSIGNMENTS, "updated_by", "btrim(updated_by) <> ''"),
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{EMPLOYEE_ASSIGNMENTS}_review_id"),
        EMPLOYEE_ASSIGNMENTS,
        ["review_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{EMPLOYEE_ASSIGNMENTS}_employee_id"),
        EMPLOYEE_ASSIGNMENTS,
        ["employee_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{EMPLOYEE_ASSIGNMENTS}_status"),
        EMPLOYEE_ASSIGNMENTS,
        ["status"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{EMPLOYEE_ASSIGNMENTS}_group_assignment_id"),
        EMPLOYEE_ASSIGNMENTS,
        ["group_assignment_id"],
        schema=DOCUMENTS,
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM {DOCUMENTS}.{EMPLOYEE_ASSIGNMENTS}) THEN
                    RAISE EXCEPTION 'Cannot downgrade: review employee assignments exist';
                END IF;
                IF EXISTS (SELECT 1 FROM {DOCUMENTS}.{GROUP_ASSIGNMENTS}) THEN
                    RAISE EXCEPTION 'Cannot downgrade: review group assignments exist';
                END IF;
            END
            $$
            """
        )
    )
    op.drop_table(EMPLOYEE_ASSIGNMENTS, schema=DOCUMENTS)
    op.drop_table(GROUP_ASSIGNMENTS, schema=DOCUMENTS)
