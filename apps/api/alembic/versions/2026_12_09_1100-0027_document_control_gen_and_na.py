"""document control GEN classification and N/A uniqueness

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-09 11:00:00

DOCCTRL-065B-FINAL: additive only.
1. Seeds GEN (General / Unclassified) classification when missing.
2. Replaces the full (department, type, number) unique constraint with a
   partial unique index that still enforces uniqueness for normally numbered
   documents, while allowing multiple approved nonstandard ``N/A`` numbers.
   Accidental N/A duplicates are prevented in application rules by title.
Does not change existing documents, reviews, or other classifications.
"""

# Migration SQL is built from frozen constants only (same pattern as 0021 / 0026).
# ruff: noqa: S608

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | Sequence[str] | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
ACTOR = "migration-0027"
DOCS = "controlled_documents"

GEN = (
    "GEN",
    "General / Unclassified",
    "Plant-wide, cross-departmental, or not-yet-classified controlled documents",
    20,
)

# Matches normalize_document_number_key("N/A").
NONSTANDARD_NUMBER_KEY = "n/a"


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            f"""
            INSERT INTO {DOCUMENTS}.document_classifications
                (code, name, description, active, display_order, created_by, updated_by)
            VALUES
                (:code, :name, :description, true, :display_order, :actor, :actor)
            ON CONFLICT (code) DO NOTHING
            """
        ),
        {
            "code": GEN[0],
            "name": GEN[1],
            "description": GEN[2],
            "display_order": GEN[3],
            "actor": ACTOR,
        },
    )

    op.drop_constraint(
        f"uq_{DOCS}_dept_type_number",
        DOCS,
        schema=DOCUMENTS,
        type_="unique",
    )
    op.create_index(
        f"uq_{DOCS}_dept_type_number_standard",
        DOCS,
        ["department_id", "document_type", "document_number_key"],
        unique=True,
        schema=DOCUMENTS,
        postgresql_where=sa.text(f"document_number_key <> '{NONSTANDARD_NUMBER_KEY}'"),
    )


def downgrade() -> None:
    op.drop_index(
        f"uq_{DOCS}_dept_type_number_standard",
        table_name=DOCS,
        schema=DOCUMENTS,
    )
    op.create_unique_constraint(
        f"uq_{DOCS}_dept_type_number",
        DOCS,
        ["department_id", "document_type", "document_number_key"],
        schema=DOCUMENTS,
    )
    bind = op.get_bind()
    bind.execute(
        sa.text(
            f"""
            DELETE FROM {DOCUMENTS}.document_classifications
            WHERE code = :code
              AND created_by = :actor
              AND NOT EXISTS (
                SELECT 1
                FROM {DOCUMENTS}.controlled_documents d
                WHERE d.classification_id = document_classifications.id
              )
            """
        ),
        {"code": GEN[0], "actor": ACTOR},
    )
