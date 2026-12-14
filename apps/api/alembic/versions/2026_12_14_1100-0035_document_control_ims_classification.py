"""document control IMS classification

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-14 11:00:00

DOCCTRL-IMPORT-IMS: additive seed only. Adds active IMS (Integrated Management
System) classification when missing. Does not change existing classifications,
departments, or controlled documents. Prefix mapping IMS → QUAL is application
reference data (DOCUMENT_PREFIX_MAP), not a schema change.
"""

# Migration SQL is built from frozen constants only.
# ruff: noqa: S608

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | Sequence[str] | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
ACTOR = "migration-0035"

IMS = (
    "IMS",
    "Integrated Management System",
    "Integrated Management System controlled documents (prefix IMS).",
    21,
)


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
            "code": IMS[0],
            "name": IMS[1],
            "description": IMS[2],
            "display_order": IMS[3],
            "actor": ACTOR,
        },
    )


def downgrade() -> None:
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
        {"code": IMS[0], "actor": ACTOR},
    )
