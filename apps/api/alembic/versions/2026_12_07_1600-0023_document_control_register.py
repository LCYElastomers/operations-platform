"""document control register

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-07 16:00:00

Creates ``documents.controlled_documents`` for the Document Control master
register (DOCCTRL-030). Document types and statuses remain application
reference catalogs (not PostgreSQL enums). Does not create review-cycle tables
and does not seed documents.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | Sequence[str] | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"

DOCUMENT_TYPES = (
    "sop",
    "work_instruction",
    "policy",
    "procedure",
    "form",
    "checklist",
    "manual",
    "other",
)
DOCUMENT_STATUSES = ("draft", "active", "inactive", "archived")
DOCUMENT_SOURCES = ("manual", "operatorhub", "spreadsheet")


def _ck(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    t = "controlled_documents"
    op.create_table(
        t,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("document_number", sa.Text(), nullable=False),
        sa.Column("document_number_key", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("document_type", sa.Text(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Text(), nullable=False),
        sa.Column("review_frequency_days", sa.Integer(), nullable=False),
        sa.Column("due_next", sa.Date(), nullable=True),
        sa.Column("last_completed_on", sa.Date(), nullable=True),
        sa.Column("document_owner", sa.Text(), nullable=False),
        sa.Column("sharepoint_url", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'active'"), nullable=False),
        sa.Column("source", sa.Text(), server_default=sa.text("'manual'"), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Text(), nullable=True),
        sa.Column("archive_reason", sa.Text(), nullable=True),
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
            ["department_id"],
            [f"{DOCUMENTS}.departments.id"],
            name=op.f(f"fk_{t}_department_id_departments"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
        sa.UniqueConstraint(
            "department_id",
            "document_type",
            "document_number_key",
            name="uq_controlled_documents_dept_type_number",
        ),
        _ck(t, "document_number", "btrim(document_number) <> '' AND char_length(document_number) <= 100"),
        _ck(
            t,
            "document_number_key",
            "btrim(document_number_key) <> '' AND char_length(document_number_key) <= 100",
        ),
        _ck(t, "title", "btrim(title) <> '' AND char_length(title) <= 500"),
        _ck(t, "document_type", _in("document_type", DOCUMENT_TYPES)),
        _ck(t, "revision", "btrim(revision) <> '' AND char_length(revision) <= 50"),
        _ck(t, "review_frequency_days", "review_frequency_days >= 1"),
        _ck(t, "document_owner", "btrim(document_owner) <> '' AND char_length(document_owner) <= 200"),
        _ck(
            t,
            "sharepoint_url",
            "sharepoint_url IS NULL OR (btrim(sharepoint_url) <> '' AND char_length(sharepoint_url) <= 2000)",
        ),
        _ck(t, "sharepoint_url_https", "sharepoint_url IS NULL OR sharepoint_url ~* '^https://'"),
        _ck(t, "status", _in("status", DOCUMENT_STATUSES)),
        _ck(t, "source", _in("source", DOCUMENT_SOURCES)),
        _ck(
            t,
            "source_id",
            "source_id IS NULL OR (btrim(source_id) <> '' AND char_length(source_id) <= 200)",
        ),
        _ck(t, "version", "version >= 1"),
        _ck(t, "archive_reason", "(archived_at IS NULL) = (archive_reason IS NULL)"),
        _ck(
            t,
            "archive_reason_text",
            "archive_reason IS NULL OR (btrim(archive_reason) <> '' AND char_length(archive_reason) <= 1000)",
        ),
        _ck(t, "archived_status", "(status = 'archived') = (archived_at IS NOT NULL)"),
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_controlled_documents_department_id",
        t,
        ["department_id"],
        schema=DOCUMENTS,
    )
    op.create_index("ix_controlled_documents_status", t, ["status"], schema=DOCUMENTS)
    op.create_index("ix_controlled_documents_due_next", t, ["due_next"], schema=DOCUMENTS)
    op.create_index(
        "ix_controlled_documents_document_type",
        t,
        ["document_type"],
        schema=DOCUMENTS,
    )


def downgrade() -> None:
    t = "controlled_documents"
    op.drop_index("ix_controlled_documents_document_type", table_name=t, schema=DOCUMENTS)
    op.drop_index("ix_controlled_documents_due_next", table_name=t, schema=DOCUMENTS)
    op.drop_index("ix_controlled_documents_status", table_name=t, schema=DOCUMENTS)
    op.drop_index("ix_controlled_documents_department_id", table_name=t, schema=DOCUMENTS)
    op.drop_table(t, schema=DOCUMENTS)
