"""document control department description

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-07 15:00:00

Adds an optional ``description`` column to ``documents.departments`` for
Document Control department administration (DOCCTRL-020). Does not alter or
reseed existing department rows.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | Sequence[str] | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"


def upgrade() -> None:
    op.add_column(
        "departments",
        sa.Column("description", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        op.f("ck_departments_description"),
        "departments",
        "description IS NULL OR ("
        "description = btrim(description) AND description <> '' "
        "AND char_length(description) <= 1000)",
        schema=DOCUMENTS,
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_departments_description"),
        "departments",
        schema=DOCUMENTS,
        type_="check",
    )
    op.drop_column("departments", "description", schema=DOCUMENTS)
