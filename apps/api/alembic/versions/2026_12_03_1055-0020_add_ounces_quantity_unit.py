"""add ounces quantity unit for spill / release details

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-03 10:55:00

Adds ``ounces`` ("Ounces") to ``safety.incident_detail_codes`` under the
``quantity_unit`` taxonomy so Spill / Release (LOPC) details can record
quantities in ounces. Preserves all existing units and records.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "INSERT INTO safety.incident_detail_codes "
            "(taxonomy, code, name, display_order, active) "
            "VALUES ('quantity_unit', 'ounces', 'Ounces', 8, true) "
            "ON CONFLICT (taxonomy, code) DO NOTHING"
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM safety.incident_detail_codes "
            "WHERE taxonomy = 'quantity_unit' AND code = 'ounces'"
        )
    )
