"""document control reviews

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-07 17:00:00

Adds review cycles and required-change actions for Document Control
(DOCCTRL-040). Adds ``requires_secondary_approval`` on the register. Does not
seed reviews or send notifications.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | Sequence[str] | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"

REVIEW_STATUSES = (
    "scheduled",
    "in_review",
    "changes_required",
    "ready_for_signoff",
    "pending_approval",
    "completed",
)
REVIEW_OUTCOMES = ("no_change", "changes_completed")
ACTION_STATUSES = ("open", "resolved")


def _ck(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.add_column(
        "controlled_documents",
        sa.Column(
            "requires_secondary_approval",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        schema=DOCUMENTS,
    )

    reviews = "document_reviews"
    op.create_table(
        reviews,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "status", sa.Text(), server_default=sa.text("'scheduled'"), nullable=False
        ),
        sa.Column("assigned_reviewer_user_id", sa.Text(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("frequency_days_snapshot", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("general_findings", sa.Text(), nullable=True),
        sa.Column("operator_feedback_summary", sa.Text(), nullable=True),
        sa.Column("additional_notes", sa.Text(), nullable=True),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("revision_at_sign_off", sa.Text(), nullable=True),
        sa.Column(
            "revision_verified",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("signed_off_by", sa.Text(), nullable=True),
        sa.Column("signed_off_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "requires_secondary_approval",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("secondary_approver", sa.Text(), nullable=True),
        sa.Column("secondary_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            [f"{DOCUMENTS}.controlled_documents.id"],
            name=op.f(f"fk_{reviews}_document_id_controlled_documents"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{reviews}")),
        _ck(reviews, "status", _in("status", REVIEW_STATUSES)),
        _ck(
            reviews,
            "outcome",
            f"outcome IS NULL OR {_in('outcome', REVIEW_OUTCOMES)}",
        ),
        _ck(reviews, "frequency_days_snapshot", "frequency_days_snapshot >= 1"),
        _ck(reviews, "version", "version >= 1"),
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_document_reviews_document_id", reviews, ["document_id"], schema=DOCUMENTS
    )
    op.create_index("ix_document_reviews_status", reviews, ["status"], schema=DOCUMENTS)
    op.create_index(
        "ix_document_reviews_due_date", reviews, ["due_date"], schema=DOCUMENTS
    )
    op.create_index(
        "ix_document_reviews_assigned_reviewer",
        reviews,
        ["assigned_reviewer_user_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        "uq_document_reviews_one_open_per_document",
        reviews,
        ["document_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'completed'"),
        schema=DOCUMENTS,
    )

    actions = "document_review_actions"
    op.create_table(
        actions,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("review_id", sa.BigInteger(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("existing_wording", sa.Text(), nullable=True),
        sa.Column("proposed_change", sa.Text(), nullable=True),
        sa.Column("reason_for_change", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'open'"), nullable=False),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["review_id"],
            [f"{DOCUMENTS}.document_reviews.id"],
            name=op.f(f"fk_{actions}_review_id_document_reviews"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{actions}")),
        _ck(actions, "status", _in("status", ACTION_STATUSES)),
        _ck(
            actions,
            "description",
            "btrim(description) <> '' AND char_length(description) <= 4000",
        ),
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_document_review_actions_review_id",
        actions,
        ["review_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_document_review_actions_status", actions, ["status"], schema=DOCUMENTS
    )


def downgrade() -> None:
    op.drop_index(
        "ix_document_review_actions_status",
        table_name="document_review_actions",
        schema=DOCUMENTS,
    )
    op.drop_index(
        "ix_document_review_actions_review_id",
        table_name="document_review_actions",
        schema=DOCUMENTS,
    )
    op.drop_table("document_review_actions", schema=DOCUMENTS)
    op.drop_index(
        "uq_document_reviews_one_open_per_document",
        table_name="document_reviews",
        schema=DOCUMENTS,
    )
    op.drop_index(
        "ix_document_reviews_assigned_reviewer",
        table_name="document_reviews",
        schema=DOCUMENTS,
    )
    op.drop_index(
        "ix_document_reviews_due_date", table_name="document_reviews", schema=DOCUMENTS
    )
    op.drop_index(
        "ix_document_reviews_status", table_name="document_reviews", schema=DOCUMENTS
    )
    op.drop_index(
        "ix_document_reviews_document_id",
        table_name="document_reviews",
        schema=DOCUMENTS,
    )
    op.drop_table("document_reviews", schema=DOCUMENTS)
    op.drop_column(
        "controlled_documents", "requires_secondary_approval", schema=DOCUMENTS
    )
