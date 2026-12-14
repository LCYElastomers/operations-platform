"""document control nullable frequency + metadata verification

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-14 12:00:00

Exception-approved Excel imports: allow controlled_documents.review_frequency_days
(and document_reviews.frequency_days_snapshot) to be NULL when frequency is
missing or ambiguous. Add metadata verification columns so Needs Verification
stays separate from review compliance. Existing rows default to verified with
empty issues. Does not invent frequencies or rewrite due dates.
"""

# Migration SQL is built from frozen constants only.
# ruff: noqa: S608

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0036"
down_revision: str | Sequence[str] | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
DOCUMENTS_TABLE = "controlled_documents"
REVIEWS_TABLE = "document_reviews"
FREQ_CK = "ck_controlled_documents_review_frequency_days"
SNAPSHOT_CK = "ck_document_reviews_frequency_days_snapshot"
META_STATUS_CK = "ck_controlled_documents_metadata_verification_status"


def upgrade() -> None:
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{DOCUMENTS_TABLE} '
            f'DROP CONSTRAINT IF EXISTS "{FREQ_CK}"'
        )
    )
    op.alter_column(
        DOCUMENTS_TABLE,
        "review_frequency_days",
        existing_type=sa.Integer(),
        nullable=True,
        schema=DOCUMENTS,
    )
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{DOCUMENTS_TABLE} '
            f'ADD CONSTRAINT "{FREQ_CK}" '
            "CHECK (review_frequency_days IS NULL OR review_frequency_days >= 1)"
        )
    )

    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{REVIEWS_TABLE} '
            f'DROP CONSTRAINT IF EXISTS "{SNAPSHOT_CK}"'
        )
    )
    op.alter_column(
        REVIEWS_TABLE,
        "frequency_days_snapshot",
        existing_type=sa.Integer(),
        nullable=True,
        schema=DOCUMENTS,
    )
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{REVIEWS_TABLE} '
            f'ADD CONSTRAINT "{SNAPSHOT_CK}" '
            "CHECK (frequency_days_snapshot IS NULL OR frequency_days_snapshot >= 1)"
        )
    )

    op.add_column(
        DOCUMENTS_TABLE,
        sa.Column(
            "metadata_verification_status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'verified'"),
        ),
        schema=DOCUMENTS,
    )
    op.add_column(
        DOCUMENTS_TABLE,
        sa.Column(
            "metadata_issues",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        schema=DOCUMENTS,
    )
    op.add_column(
        DOCUMENTS_TABLE,
        sa.Column("metadata_verified_at", sa.DateTime(timezone=True), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        DOCUMENTS_TABLE,
        sa.Column("metadata_verified_by", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{DOCUMENTS_TABLE} '
            f'ADD CONSTRAINT "{META_STATUS_CK}" '
            "CHECK (metadata_verification_status IN ('verified', 'needs_verification'))"
        )
    )
    op.create_index(
        "ix_controlled_documents_metadata_verification_status",
        DOCUMENTS_TABLE,
        ["metadata_verification_status"],
        schema=DOCUMENTS,
    )


def downgrade() -> None:
    conn = op.get_bind()
    null_freq = conn.execute(
        sa.text(
            f"SELECT count(*) FROM {DOCUMENTS}.{DOCUMENTS_TABLE} "
            "WHERE review_frequency_days IS NULL"
        )
    ).scalar()
    if null_freq:
        raise RuntimeError(
            f"Cannot downgrade 0036: {null_freq} controlled_documents row(s) "
            "have NULL review_frequency_days. Set frequencies before reverting."
        )
    null_snap = conn.execute(
        sa.text(
            f"SELECT count(*) FROM {DOCUMENTS}.{REVIEWS_TABLE} "
            "WHERE frequency_days_snapshot IS NULL"
        )
    ).scalar()
    if null_snap:
        raise RuntimeError(
            f"Cannot downgrade 0036: {null_snap} document_reviews row(s) "
            "have NULL frequency_days_snapshot. Fix snapshots before reverting."
        )

    op.drop_index(
        "ix_controlled_documents_metadata_verification_status",
        table_name=DOCUMENTS_TABLE,
        schema=DOCUMENTS,
    )
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{DOCUMENTS_TABLE} '
            f'DROP CONSTRAINT IF EXISTS "{META_STATUS_CK}"'
        )
    )
    op.drop_column(DOCUMENTS_TABLE, "metadata_verified_by", schema=DOCUMENTS)
    op.drop_column(DOCUMENTS_TABLE, "metadata_verified_at", schema=DOCUMENTS)
    op.drop_column(DOCUMENTS_TABLE, "metadata_issues", schema=DOCUMENTS)
    op.drop_column(DOCUMENTS_TABLE, "metadata_verification_status", schema=DOCUMENTS)

    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{REVIEWS_TABLE} '
            f'DROP CONSTRAINT IF EXISTS "{SNAPSHOT_CK}"'
        )
    )
    op.alter_column(
        REVIEWS_TABLE,
        "frequency_days_snapshot",
        existing_type=sa.Integer(),
        nullable=False,
        schema=DOCUMENTS,
    )
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{REVIEWS_TABLE} '
            f'ADD CONSTRAINT "{SNAPSHOT_CK}" '
            "CHECK (frequency_days_snapshot >= 1)"
        )
    )

    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{DOCUMENTS_TABLE} '
            f'DROP CONSTRAINT IF EXISTS "{FREQ_CK}"'
        )
    )
    op.alter_column(
        DOCUMENTS_TABLE,
        "review_frequency_days",
        existing_type=sa.Integer(),
        nullable=False,
        schema=DOCUMENTS,
    )
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{DOCUMENTS_TABLE} '
            f'ADD CONSTRAINT "{FREQ_CK}" '
            "CHECK (review_frequency_days >= 1)"
        )
    )
