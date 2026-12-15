"""document control review-round SOP packet evidence

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-15 21:00:00

Stores metadata for manually uploaded SOP copies used in complete packets.
Binary content lives on the configured evidence filesystem, not in PostgreSQL.
"""

# ruff: noqa: E501

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | Sequence[str] | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
TABLE = "review_round_sop_copies"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "review_id",
            sa.BigInteger(),
            sa.ForeignKey(f"{DOCUMENTS}.document_reviews.id"),
            nullable=False,
        ),
        sa.Column(
            "round_id",
            sa.BigInteger(),
            sa.ForeignKey(f"{DOCUMENTS}.document_review_rounds.id"),
            nullable=False,
        ),
        sa.Column("original_filename", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("file_extension", sa.Text(), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("confirmed_current_copy", sa.Boolean(), nullable=False),
        sa.Column("user_confirmed_revision", sa.Text(), nullable=True),
        sa.Column("storage_relpath", sa.Text(), nullable=False),
        sa.Column("converted_pdf_relpath", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("uploaded_by", sa.Text(), nullable=False),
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
            "char_length(btrim(original_filename)) BETWEEN 1 AND 255",
            name="original_filename",
        ),
        sa.CheckConstraint(
            "file_extension IN ('pdf', 'docx')",
            name="file_extension",
        ),
        sa.CheckConstraint("byte_size > 0", name="byte_size"),
        sa.CheckConstraint(
            "status IN ('ready', 'converting', 'failed')",
            name="status",
        ),
        sa.CheckConstraint(
            "confirmed_current_copy = true",
            name="confirmed_current_copy",
        ),
        sa.UniqueConstraint("round_id", name="uq_review_round_sop_copies_round"),
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_review_round_sop_copies_review_id",
        TABLE,
        ["review_id"],
        schema=DOCUMENTS,
    )


def downgrade() -> None:
    op.drop_index("ix_review_round_sop_copies_review_id", table_name=TABLE, schema=DOCUMENTS)
    op.drop_table(TABLE, schema=DOCUMENTS)
