"""document control workbook fields

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-08 16:00:00

Aligns Document Control with Jennifer's master workbook fields:
classification catalog, revision effective date, expanded document types,
and calendar frequency units (days / months / years). Additive only; does
not import workbook rows or alter completed review history content.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | Sequence[str] | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
ACTOR = "migration-0025"

DOCUMENT_TYPES = (
    "sop",
    "work_instruction",
    "policy",
    "procedure",
    "form",
    "checklist",
    "manual",
    "method",
    "matrix",
    "register",
    "map",
    "evaluation",
    "reference",
    "chart",
    "rms",
    "other",
)
FREQUENCY_UNITS = ("days", "months", "years")

# Starter catalog — editable via Document Control admin. Replace/extend when
# Jennifer's workbook classification column is confirmed.
CLASSIFICATIONS = (
    ("CTRL", "Controlled", 1),
    ("REF", "Reference", 2),
    ("EXT", "External", 3),
    ("INFO", "Informational", 4),
)

CLASSIFICATION_CODE_PATTERN = "^[A-Z][A-Z0-9]{1,15}$"


def _ck(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    classifications = "document_classifications"
    op.create_table(
        classifications,
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{classifications}")),
        sa.UniqueConstraint("code", name=op.f(f"uq_{classifications}_code")),
        _ck(classifications, "code", f"code ~ '{CLASSIFICATION_CODE_PATTERN}'"),
        _ck(
            classifications,
            "name",
            "name = btrim(name) AND name <> '' AND char_length(name) <= 200",
        ),
        _ck(
            classifications,
            "description",
            "description IS NULL OR ("
            "description = btrim(description) AND description <> '' "
            "AND char_length(description) <= 1000)",
        ),
        _ck(classifications, "display_order", "display_order >= 0"),
        schema=DOCUMENTS,
    )

    bind = op.get_bind()
    for code, name, order in CLASSIFICATIONS:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {DOCUMENTS}.{classifications}
                    (code, name, active, display_order, created_by, updated_by)
                VALUES
                    (:code, :name, true, :display_order, :actor, :actor)
                """
            ),
            {
                "code": code,
                "name": name,
                "display_order": order,
                "actor": ACTOR,
            },
        )

    docs = "controlled_documents"
    op.add_column(
        docs,
        sa.Column("revision_effective_date", sa.Date(), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        docs,
        sa.Column("classification_id", sa.Integer(), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        docs,
        sa.Column(
            "review_frequency_unit",
            sa.Text(),
            server_default=sa.text("'days'"),
            nullable=False,
        ),
        schema=DOCUMENTS,
    )
    op.create_foreign_key(
        op.f(f"fk_{docs}_classification_id_{classifications}"),
        docs,
        classifications,
        ["classification_id"],
        ["id"],
        source_schema=DOCUMENTS,
        referent_schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{docs}_classification_id"),
        docs,
        ["classification_id"],
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        op.f(f"ck_{docs}_review_frequency_unit"),
        docs,
        _in("review_frequency_unit", FREQUENCY_UNITS),
        schema=DOCUMENTS,
    )

    op.drop_constraint(
        op.f(f"ck_{docs}_document_type"),
        docs,
        schema=DOCUMENTS,
        type_="check",
    )
    op.create_check_constraint(
        op.f(f"ck_{docs}_document_type"),
        docs,
        _in("document_type", DOCUMENT_TYPES),
        schema=DOCUMENTS,
    )

    reviews = "document_reviews"
    op.add_column(
        reviews,
        sa.Column(
            "frequency_unit_snapshot",
            sa.Text(),
            server_default=sa.text("'days'"),
            nullable=False,
        ),
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        op.f(f"ck_{reviews}_frequency_unit_snapshot"),
        reviews,
        _in("frequency_unit_snapshot", FREQUENCY_UNITS),
        schema=DOCUMENTS,
    )


def downgrade() -> None:
    reviews = "document_reviews"
    docs = "controlled_documents"
    classifications = "document_classifications"

    op.drop_constraint(
        op.f(f"ck_{reviews}_frequency_unit_snapshot"),
        reviews,
        schema=DOCUMENTS,
        type_="check",
    )
    op.drop_column(reviews, "frequency_unit_snapshot", schema=DOCUMENTS)

    op.drop_constraint(
        op.f(f"ck_{docs}_document_type"),
        docs,
        schema=DOCUMENTS,
        type_="check",
    )
    legacy_types = (
        "sop",
        "work_instruction",
        "policy",
        "procedure",
        "form",
        "checklist",
        "manual",
        "other",
    )
    op.execute(
        sa.text(
            f"""
            UPDATE {DOCUMENTS}.{docs}
            SET document_type = 'other'
            WHERE document_type NOT IN ({", ".join(repr(v) for v in legacy_types)})
            """
        )
    )
    op.create_check_constraint(
        op.f(f"ck_{docs}_document_type"),
        docs,
        _in("document_type", legacy_types),
        schema=DOCUMENTS,
    )

    op.drop_constraint(
        op.f(f"ck_{docs}_review_frequency_unit"),
        docs,
        schema=DOCUMENTS,
        type_="check",
    )
    op.drop_index(op.f(f"ix_{docs}_classification_id"), table_name=docs, schema=DOCUMENTS)
    op.drop_constraint(
        op.f(f"fk_{docs}_classification_id_{classifications}"),
        docs,
        schema=DOCUMENTS,
        type_="foreignkey",
    )
    op.drop_column(docs, "review_frequency_unit", schema=DOCUMENTS)
    op.drop_column(docs, "classification_id", schema=DOCUMENTS)
    op.drop_column(docs, "revision_effective_date", schema=DOCUMENTS)
    op.drop_table(classifications, schema=DOCUMENTS)
