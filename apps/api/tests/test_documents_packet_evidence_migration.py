"""Guards for migration 0042 (review-round SOP packet evidence)."""

from __future__ import annotations

from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
MIGRATION_0042 = next(VERSIONS.glob("*-0042_document_control_round_sop_copies.py"))


def test_migration_0042_is_additive() -> None:
    source = MIGRATION_0042.read_text(encoding="utf-8")
    assert 'revision: str = "0042"' in source
    assert 'down_revision: str | Sequence[str] | None = "0041"' in source
    assert "review_round_sop_copies" in source
    assert "storage_relpath" in source
    assert "confirmed_current_copy = true" in source
    assert "op.drop_table" not in source.split("def upgrade")[1].split("def downgrade")[0]
