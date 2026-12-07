"""document control foundation

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-07 14:00:00

Creates the ``documents`` schema (if missing) and the department catalog table.
Seeds the eight agreed departments. Adds ``documentControl.*`` permissions,
grants them to ADMIN, and creates the standard roles DOCUMENT_CONTROL_ADMIN and
DOCUMENT_CONTROL_USER. Does not create controlled-document or review tables, and
does not assign the new roles to any user.
"""

# Migration SQL is built from frozen constants only (same pattern as 0015 / 0018).
# ruff: noqa: S608

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | Sequence[str] | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
CORE = "core"
ACTOR = "migration-0021"

PERMISSIONS = (
    "documentControl.view",
    "documentControl.create",
    "documentControl.edit",
    "documentControl.archive",
    "documentControl.manageReviews",
    "documentControl.review",
    "documentControl.approve",
    "documentControl.export",
    "documentControl.admin",
    "documentControl.import",
)
MODULE_LABELS = {"documentControl": "Document Control"}
ROLE_GRANTS = {
    "ADMIN": PERMISSIONS,
}

NEW_ROLES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "DOCUMENT_CONTROL_ADMIN",
        "Document Control Admin",
        "Administers Document Control: department catalog, controlled documents, reviews, "
        "approvals, imports and exports. No user, role, Quality or Safety administration.",
        ("app.view", *PERMISSIONS),
    ),
    (
        "DOCUMENT_CONTROL_USER",
        "Document Control User",
        "Views Document Control, creates and edits documents, manages and performs reviews, "
        "and exports. Does not administer departments, approve as secondary approver, archive "
        "or import.",
        (
            "app.view",
            "documentControl.view",
            "documentControl.create",
            "documentControl.edit",
            "documentControl.manageReviews",
            "documentControl.review",
            "documentControl.export",
        ),
    ),
)

# (code, name, display_order) — keep equal to app.documents.reference.DEPARTMENTS.
DEPARTMENTS = (
    ("PROD", "Production", 1),
    ("QUAL", "Quality", 2),
    ("MAINT", "Maintenance", 3),
    ("ENV", "Environmental", 4),
    ("LAB", "Laboratory", 5),
    ("SAFE", "Safety", 6),
    ("ENG", "Engineering", 7),
    ("IT", "Information Technology", 8),
)

DEPARTMENT_CODE_PATTERN = "^[A-Z][A-Z0-9]{1,15}$"


def _ck(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _ensure_schema() -> None:
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = '{DOCUMENTS}') THEN
                    CREATE SCHEMA {DOCUMENTS};
                END IF;
            END
            $$
            """
        )
    )


def _create_departments() -> None:
    t = "departments"
    op.create_table(
        t,
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("updated_by", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
        sa.UniqueConstraint("code", name=op.f(f"uq_{t}_code")),
        _ck(t, "code", f"code ~ '{DEPARTMENT_CODE_PATTERN}'"),
        _ck(t, "name", "name = btrim(name) AND name <> '' AND char_length(name) <= 200"),
        _ck(t, "display_order", "display_order >= 0"),
        schema=DOCUMENTS,
    )


def _seed_departments() -> None:
    values = ",\n            ".join(
        f"('{code}', '{name}', {order}, '{ACTOR}', '{ACTOR}')"
        for code, name, order in DEPARTMENTS
    )
    op.execute(
        sa.text(
            f"""
            INSERT INTO {DOCUMENTS}.departments
                (code, name, display_order, created_by, updated_by)
            SELECT v.code, v.name, v.display_order, v.created_by, v.updated_by
            FROM (VALUES
            {values}
            ) AS v (code, name, display_order, created_by, updated_by)
            ON CONFLICT (code) DO NOTHING
            """
        )
    )


def _grant() -> None:
    op.bulk_insert(
        sa.table(
            "permissions",
            sa.column("code", sa.Text),
            sa.column("module", sa.Text),
            sa.column("description", sa.Text),
            schema=CORE,
        ),
        [
            {
                "code": code,
                "module": "documentControl",
                "description": f"{MODULE_LABELS['documentControl']}: {code.split('.', 1)[1]}",
            }
            for code in PERMISSIONS
        ],
    )
    op.bulk_insert(
        sa.table(
            "roles",
            sa.column("code", sa.Text),
            sa.column("name", sa.Text),
            sa.column("description", sa.Text),
            sa.column("is_system", sa.Boolean),
            schema=CORE,
        ),
        [
            {
                "code": code,
                "name": name,
                "description": description,
                "is_system": True,
            }
            for code, name, description, _ in NEW_ROLES
        ],
    )
    grants = [(role, permission) for role, codes in ROLE_GRANTS.items() for permission in codes]
    for code, _, _, permissions in NEW_ROLES:
        grants += [(code, permission) for permission in permissions]
    values = ",\n            ".join(f"('{role}', '{permission}')" for role, permission in grants)
    op.execute(
        sa.text(
            f"""
            INSERT INTO {CORE}.role_permissions (role_code, permission_code)
            SELECT v.role_code, v.permission_code
            FROM (VALUES
            {values}
            ) AS v (role_code, permission_code)
            WHERE EXISTS (SELECT 1 FROM {CORE}.roles r WHERE r.code = v.role_code)
            ON CONFLICT DO NOTHING
            """
        )
    )


def upgrade() -> None:
    _ensure_schema()
    _create_departments()
    _seed_departments()
    _grant()


DOWNGRADE_GUARD = f"""
    DO $$
    BEGIN
        IF EXISTS (
            SELECT 1 FROM {CORE}.user_roles
            WHERE role_code IN ('DOCUMENT_CONTROL_ADMIN', 'DOCUMENT_CONTROL_USER')
        ) THEN
            RAISE EXCEPTION
                'Cannot downgrade: users hold a Document Control role';
        END IF;
    END
    $$
"""


def downgrade() -> None:
    op.execute(sa.text(DOWNGRADE_GUARD))
    codes = ", ".join(f"'{code}'" for code in PERMISSIONS)
    role_codes = ", ".join(f"'{code}'" for code, _, _, _ in NEW_ROLES)
    op.execute(sa.text(f"DELETE FROM {CORE}.role_permissions WHERE permission_code IN ({codes})"))
    op.execute(sa.text(f"DELETE FROM {CORE}.role_permissions WHERE role_code IN ({role_codes})"))
    op.execute(sa.text(f"DELETE FROM {CORE}.roles WHERE code IN ({role_codes})"))
    op.execute(sa.text(f"DELETE FROM {CORE}.permissions WHERE code IN ({codes})"))
    op.drop_table("departments", schema=DOCUMENTS)
