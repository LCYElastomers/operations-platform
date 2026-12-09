"""document control prefix mapping catalogs

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-09 10:00:00

DOCCTRL-065B-MAPPING: additive seed only. Adds Customer Service (CSR) and
Logistics (LOG) departments when missing, and seeds document-prefix
classifications used by the preview-only importer. Does not change existing
departments, CTRL/REF/EXT/INFO classifications, or controlled documents.
"""

# Migration SQL is built from frozen constants only (same pattern as 0021 / 0025).
# ruff: noqa: S608

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | Sequence[str] | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
ACTOR = "migration-0026"

# Additive departments for approved owning orgs (existing eight preserved).
NEW_DEPARTMENTS = (
    ("CSR", "Customer Service", 9),
    ("LOG", "Logistics", 10),
)

# Classification codes match approved document prefixes.
PREFIX_CLASSIFICATIONS = (
    ("CSR", "Customer Service", 10),
    ("EMS", "Environmental Management System", 11),
    ("MANT", "Maintenance", 12),
    ("LAB", "Quality Control / Laboratory", 13),
    ("PSM", "Process Safety Management", 14),
    ("QMS", "Quality Management System", 15),
    ("RMS", "Raw Material Specification", 16),
    ("SMS", "Safety Management System", 17),
    ("TS", "Technical Service", 18),
    ("WHS", "Warehouse", 19),
)


def upgrade() -> None:
    bind = op.get_bind()
    for code, name, order in NEW_DEPARTMENTS:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {DOCUMENTS}.departments
                    (code, name, active, display_order, created_by, updated_by)
                VALUES
                    (:code, :name, true, :display_order, :actor, :actor)
                ON CONFLICT (code) DO NOTHING
                """
            ),
            {
                "code": code,
                "name": name,
                "display_order": order,
                "actor": ACTOR,
            },
        )

    for code, name, order in PREFIX_CLASSIFICATIONS:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {DOCUMENTS}.document_classifications
                    (code, name, active, display_order, created_by, updated_by)
                VALUES
                    (:code, :name, true, :display_order, :actor, :actor)
                ON CONFLICT (code) DO NOTHING
                """
            ),
            {
                "code": code,
                "name": name,
                "display_order": order,
                "actor": ACTOR,
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    for code, _, _ in PREFIX_CLASSIFICATIONS:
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
            {"code": code, "actor": ACTOR},
        )
    for code, _, _ in NEW_DEPARTMENTS:
        bind.execute(
            sa.text(
                f"""
                DELETE FROM {DOCUMENTS}.departments
                WHERE code = :code
                  AND created_by = :actor
                  AND NOT EXISTS (
                    SELECT 1
                    FROM {DOCUMENTS}.controlled_documents d
                    WHERE d.department_id = departments.id
                  )
                """
            ),
            {"code": code, "actor": ACTOR},
        )
