"""document control import runs

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-10 16:00:00

DOCCTRL-065C: additive tables for controlled workbook import approvals,
execution history, and per-row lineage. Does not alter controlled_documents
identities or seed any workbook rows.
"""

# Migration SQL is built from frozen constants only.
# ruff: noqa: S608

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0030"
down_revision: str | Sequence[str] | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
APPROVALS = "document_import_approvals"
RUNS = "document_import_runs"
ROWS = "document_import_run_rows"

APPROVAL_STATUSES = ("pending", "used", "expired", "invalidated")
RUN_STATUSES = ("applied", "failed", "nothing_to_apply")
ROW_OUTCOMES = ("created", "updated", "skipped", "rejected", "excluded")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.create_table(
        APPROVALS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_file_name", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.Text(), nullable=False),
        sa.Column("source_worksheet", sa.Text(), nullable=False),
        sa.Column("options_json", postgresql.JSONB(), nullable=False),
        sa.Column("fingerprint_sha256", sa.Text(), nullable=False),
        sa.Column("approved_excel_rows", postgresql.JSONB(), nullable=False),
        sa.Column("summary_json", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("import_run_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{APPROVALS}")),
        sa.CheckConstraint(
            f"status IN ({_in(APPROVAL_STATUSES)})",
            name=op.f(f"ck_{APPROVALS}_status"),
        ),
        sa.CheckConstraint(
            "source_sha256 ~ '^[0-9a-f]{64}$'",
            name=op.f(f"ck_{APPROVALS}_source_sha256"),
        ),
        sa.CheckConstraint(
            "fingerprint_sha256 ~ '^[0-9a-f]{64}$'",
            name=op.f(f"ck_{APPROVALS}_fingerprint_sha256"),
        ),
        sa.CheckConstraint(
            "btrim(source_file_name) <> ''",
            name=op.f(f"ck_{APPROVALS}_source_file_name"),
        ),
        sa.CheckConstraint(
            "btrim(source_worksheet) <> ''",
            name=op.f(f"ck_{APPROVALS}_source_worksheet"),
        ),
        sa.CheckConstraint(
            "btrim(created_by) <> ''",
            name=op.f(f"ck_{APPROVALS}_created_by"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f(f"ck_{APPROVALS}_expires_at"),
        ),
        sa.CheckConstraint(
            "(status = 'used') = (used_at IS NOT NULL)",
            name=op.f(f"ck_{APPROVALS}_used"),
        ),
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{APPROVALS}_status"),
        APPROVALS,
        ["status"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{APPROVALS}_created_at"),
        APPROVALS,
        ["created_at"],
        schema=DOCUMENTS,
    )

    op.create_table(
        RUNS,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("approval_id", sa.Uuid(), nullable=True),
        sa.Column("source_file_name", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.Text(), nullable=False),
        sa.Column("source_worksheet", sa.Text(), nullable=False),
        sa.Column("initiated_by", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("analyzed_count", sa.Integer(), nullable=False),
        sa.Column("created_count", sa.Integer(), nullable=False),
        sa.Column("updated_count", sa.Integer(), nullable=False),
        sa.Column("skipped_count", sa.Integer(), nullable=False),
        sa.Column("rejected_count", sa.Integer(), nullable=False),
        sa.Column(
            "messages",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("change_set_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{RUNS}")),
        sa.UniqueConstraint("run_id", name=op.f(f"uq_{RUNS}_run_id")),
        sa.ForeignKeyConstraint(
            ["approval_id"],
            [f"{DOCUMENTS}.{APPROVALS}.id"],
            name=op.f(f"fk_{RUNS}_approval_id"),
        ),
        sa.CheckConstraint(
            f"status IN ({_in(RUN_STATUSES)})",
            name=op.f(f"ck_{RUNS}_status"),
        ),
        sa.CheckConstraint(
            "source_sha256 ~ '^[0-9a-f]{64}$'",
            name=op.f(f"ck_{RUNS}_source_sha256"),
        ),
        sa.CheckConstraint(
            "btrim(source_file_name) <> ''",
            name=op.f(f"ck_{RUNS}_source_file_name"),
        ),
        sa.CheckConstraint(
            "btrim(source_worksheet) <> ''",
            name=op.f(f"ck_{RUNS}_source_worksheet"),
        ),
        sa.CheckConstraint(
            "btrim(initiated_by) <> ''",
            name=op.f(f"ck_{RUNS}_initiated_by"),
        ),
        sa.CheckConstraint(
            "finished_at IS NOT NULL",
            name=op.f(f"ck_{RUNS}_finished_at"),
        ),
        sa.CheckConstraint(
            "analyzed_count >= 0 AND created_count >= 0 AND updated_count >= 0 "
            "AND skipped_count >= 0 AND rejected_count >= 0",
            name=op.f(f"ck_{RUNS}_counts"),
        ),
        sa.CheckConstraint(
            "change_set_id IS NULL OR status IN ('applied', 'nothing_to_apply')",
            name=op.f(f"ck_{RUNS}_change_set"),
        ),
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{RUNS}_started_at"),
        RUNS,
        ["started_at"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{RUNS}_status"),
        RUNS,
        ["status"],
        schema=DOCUMENTS,
    )

    op.create_table(
        ROWS,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("excel_row", sa.Integer(), nullable=False),
        sa.Column("disposition", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=True),
        sa.Column("document_number", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("matched_document_id", sa.BigInteger(), nullable=True),
        sa.Column("original_source_document_number", sa.Text(), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column(
            "lineage_json",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{ROWS}")),
        sa.ForeignKeyConstraint(
            ["run_id"],
            [f"{DOCUMENTS}.{RUNS}.run_id"],
            name=op.f(f"fk_{ROWS}_run_id"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "run_id",
            "excel_row",
            name=op.f(f"uq_{ROWS}_run_excel_row"),
        ),
        sa.CheckConstraint(
            f"outcome IN ({_in(ROW_OUTCOMES)})",
            name=op.f(f"ck_{ROWS}_outcome"),
        ),
        sa.CheckConstraint(
            "excel_row >= 1",
            name=op.f(f"ck_{ROWS}_excel_row"),
        ),
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{ROWS}_run_id"),
        ROWS,
        ["run_id"],
        schema=DOCUMENTS,
    )


DOWNGRADE_GUARD = f"""
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM {DOCUMENTS}.{RUNS}) THEN
            RAISE EXCEPTION 'Cannot downgrade: Document Control import runs exist';
        END IF;
        IF EXISTS (SELECT 1 FROM {DOCUMENTS}.{APPROVALS}) THEN
            RAISE EXCEPTION 'Cannot downgrade: Document Control import approvals exist';
        END IF;
    END
    $$
"""


def downgrade() -> None:
    op.execute(sa.text(DOWNGRADE_GUARD))
    op.drop_table(ROWS, schema=DOCUMENTS)
    op.drop_table(RUNS, schema=DOCUMENTS)
    op.drop_table(APPROVALS, schema=DOCUMENTS)
