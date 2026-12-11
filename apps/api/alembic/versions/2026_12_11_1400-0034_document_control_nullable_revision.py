"""document control nullable revision

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-11 14:00:00

DOCCTRL-090: allow controlled_documents.revision to be NULL so OperatorHub
SOP imports can preserve missing revisions as unverified. Existing non-null
revision values are preserved. Sign-off still requires manual revision
verification and does not rewrite the master revision.
"""

# Migration SQL is built from frozen constants only.
# ruff: noqa: S608

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | Sequence[str] | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
TABLE = "controlled_documents"
CK_NAME = "ck_controlled_documents_revision"
MAX_DOCUMENT_REVISION = 50


def upgrade() -> None:
    op.alter_column(
        TABLE,
        "revision",
        existing_type=sa.Text(),
        nullable=True,
        schema=DOCUMENTS,
    )
    # Use exact constraint name from 0023 (avoid Alembic naming-convention prefixing).
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{TABLE} DROP CONSTRAINT IF EXISTS "{CK_NAME}"'
        )
    )
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{TABLE} ADD CONSTRAINT "{CK_NAME}" '
            f"CHECK (revision IS NULL OR (btrim(revision) <> '' "
            f"AND char_length(revision) <= {MAX_DOCUMENT_REVISION}))"
        )
    )


def downgrade() -> None:
    # Refuse downgrade while unverified (NULL) revisions exist.
    conn = op.get_bind()
    null_count = conn.execute(
        sa.text(
            f"SELECT count(*) FROM {DOCUMENTS}.{TABLE} WHERE revision IS NULL"  # noqa: S608
        )
    ).scalar()
    if null_count:
        raise RuntimeError(
            f"Cannot downgrade 0034: {null_count} controlled_documents row(s) "
            "have NULL revision. Verify revisions before reverting."
        )
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{TABLE} DROP CONSTRAINT IF EXISTS "{CK_NAME}"'
        )
    )
    op.alter_column(
        TABLE,
        "revision",
        existing_type=sa.Text(),
        nullable=False,
        schema=DOCUMENTS,
    )
    op.execute(
        sa.text(
            f'ALTER TABLE {DOCUMENTS}.{TABLE} ADD CONSTRAINT "{CK_NAME}" '
            f"CHECK (btrim(revision) <> '' AND char_length(revision) <= {MAX_DOCUMENT_REVISION})"
        )
    )
