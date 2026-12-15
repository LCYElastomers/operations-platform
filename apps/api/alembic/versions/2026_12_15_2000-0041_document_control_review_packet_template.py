"""document control review packet template settings

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-15 20:00:00

Additive singleton template for Production review packet layout.
Does not alter historical reviews or previously generated packets.
"""

# ruff: noqa: E501

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041"
down_revision: str | Sequence[str] | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
TABLE = "review_packet_templates"
ACTOR = "migration-0041"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("packet_title", sa.Text(), nullable=False),
        sa.Column("review_instructions", sa.Text(), nullable=True),
        sa.Column(
            "show_shift",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "show_employee_name",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "show_employee_number",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "show_signature",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "show_completion_date",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "feedback_entries_per_page",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("11"),
        ),
        sa.Column(
            "default_extra_feedback_pages",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "show_moc_section",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "show_rfc_field",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "show_moc_number_field",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "show_training_id_field",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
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
        sa.UniqueConstraint("code", name="uq_review_packet_templates_code"),
        sa.CheckConstraint(
            "code ~ '^[a-z][a-z0-9_]{0,31}$'",
            name="ck_review_packet_templates_code",
        ),
        sa.CheckConstraint(
            "char_length(btrim(packet_title)) BETWEEN 1 AND 200",
            name="ck_review_packet_templates_packet_title",
        ),
        sa.CheckConstraint(
            "review_instructions IS NULL OR char_length(review_instructions) <= 2000",
            name="ck_review_packet_templates_review_instructions",
        ),
        sa.CheckConstraint(
            "feedback_entries_per_page BETWEEN 1 AND 20",
            name="ck_review_packet_templates_feedback_entries",
        ),
        sa.CheckConstraint(
            "default_extra_feedback_pages BETWEEN 0 AND 10",
            name="ck_review_packet_templates_extra_feedback",
        ),
        schema=DOCUMENTS,
    )

    op.execute(
        sa.text(
            f"""
            INSERT INTO {DOCUMENTS}.{TABLE} (
                code, packet_title, review_instructions,
                show_shift, show_employee_name, show_employee_number,
                show_signature, show_completion_date,
                feedback_entries_per_page, default_extra_feedback_pages,
                show_moc_section, show_rfc_field, show_moc_number_field,
                show_training_id_field, created_by, updated_by
            ) VALUES (
                'production',
                'Annual Operating Procedure Review',
                NULL,
                true, true, true, true, true,
                11, 0,
                true, true, true, true,
                :actor, :actor
            )
            """
        ).bindparams(actor=ACTOR)
    )


def downgrade() -> None:
    op.drop_table(TABLE, schema=DOCUMENTS)
