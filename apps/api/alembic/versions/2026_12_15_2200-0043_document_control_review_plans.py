"""document control production review plans

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-15 22:00:00

Lightweight Production SOP review planning rows. Plans are not formal
document_reviews; activation creates the review + Round 1 in one transaction.
"""

# ruff: noqa: E501

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0043"
down_revision: str | Sequence[str] | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
TABLE = "document_review_plans"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "document_id",
            sa.BigInteger(),
            sa.ForeignKey(f"{DOCUMENTS}.controlled_documents.id"),
            nullable=False,
        ),
        sa.Column("coordinator_user_id", sa.Text(), nullable=False),
        sa.Column("tentative_assignment_date", sa.Date(), nullable=False),
        sa.Column("tentative_due_date", sa.Date(), nullable=False),
        sa.Column(
            "selection",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("planning_remarks", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "activated_review_id",
            sa.BigInteger(),
            sa.ForeignKey(f"{DOCUMENTS}.document_reviews.id"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("updated_by", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'ready', 'active', 'canceled')",
            name="status",
        ),
        sa.CheckConstraint(
            "char_length(btrim(coordinator_user_id)) BETWEEN 1 AND 64",
            name="coordinator_user_id",
        ),
        sa.CheckConstraint(
            "tentative_due_date >= tentative_assignment_date",
            name="tentative_due_after_assignment",
        ),
        sa.CheckConstraint(
            "(status = 'active' AND activated_at IS NOT NULL AND activated_review_id IS NOT NULL) "
            "OR (status <> 'active' AND activated_at IS NULL AND activated_review_id IS NULL)",
            name="activation_consistency",
        ),
        sa.CheckConstraint(
            "planning_remarks IS NULL OR char_length(btrim(planning_remarks)) BETWEEN 1 AND 5000",
            name="planning_remarks",
        ),
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_document_review_plans_document_id",
        TABLE,
        ["document_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_document_review_plans_status",
        TABLE,
        ["status"],
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_document_review_plans_activated_review_id",
        TABLE,
        ["activated_review_id"],
        schema=DOCUMENTS,
    )
    # One open (draft/ready) plan per document. Active/canceled do not block a new draft.
    op.execute(
        sa.text(
            f"""
            CREATE UNIQUE INDEX uq_document_review_plans_open_document
            ON {DOCUMENTS}.{TABLE} (document_id)
            WHERE status IN ('draft', 'ready')
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text(f"DROP INDEX IF EXISTS {DOCUMENTS}.uq_document_review_plans_open_document"))
    op.drop_index(
        "ix_document_review_plans_activated_review_id",
        table_name=TABLE,
        schema=DOCUMENTS,
    )
    op.drop_index("ix_document_review_plans_status", table_name=TABLE, schema=DOCUMENTS)
    op.drop_index("ix_document_review_plans_document_id", table_name=TABLE, schema=DOCUMENTS)
    op.drop_table(TABLE, schema=DOCUMENTS)
