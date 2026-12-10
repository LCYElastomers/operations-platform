"""document control document notes

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-10 17:00:00

DOCCTRL-065C-A: additive nullable notes column on controlled_documents.
Does not alter existing document identities or review history.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | Sequence[str] | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
TABLE = "controlled_documents"
MAX_DOCUMENT_NOTES = 4000


def upgrade() -> None:
    op.add_column(
        TABLE,
        sa.Column("notes", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        op.f(f"ck_{TABLE}_notes"),
        TABLE,
        f"notes IS NULL OR (btrim(notes) <> '' AND char_length(notes) <= {MAX_DOCUMENT_NOTES})",
        schema=DOCUMENTS,
    )


def downgrade() -> None:
    op.drop_constraint(op.f(f"ck_{TABLE}_notes"), TABLE, schema=DOCUMENTS, type_="check")
    op.drop_column(TABLE, "notes", schema=DOCUMENTS)
