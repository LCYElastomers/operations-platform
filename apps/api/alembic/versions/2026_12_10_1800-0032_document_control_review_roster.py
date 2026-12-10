"""document control review roster and groups

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-10 18:00:00

DOCCTRL-085: additive employee roster, assignment groups, memberships, and
narrow permissions. Seeds the twelve shift×function groups. Does not import
employees or assign reviews.
"""

# Migration SQL is built from frozen constants only.
# ruff: noqa: S608

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | Sequence[str] | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
CORE = "core"
ACTOR = "migration-0032"

EMPLOYEES = "review_employees"
GROUPS = "review_groups"
MEMBERS = "review_group_members"

PERMISSIONS = (
    "documentControl.manageGroups",
    "documentControl.manageRoster",
)

SOURCE_SYSTEMS = ("OPERATORHUB", "MUNDY_MOM", "MANUAL")
SHIFTS = ("A", "B", "C", "D")
FUNCTIONS = ("FINISHING", "REACTION", "SUPERVISOR")

# (code, name, shift, function, display_order)
SEED_GROUPS = (
    ("A_FINISHING", "A Finishing", "A", "FINISHING", 10),
    ("A_REACTION", "A Reaction", "A", "REACTION", 20),
    ("A_SUPERVISOR", "A Supervisor", "A", "SUPERVISOR", 30),
    ("B_FINISHING", "B Finishing", "B", "FINISHING", 40),
    ("B_REACTION", "B Reaction", "B", "REACTION", 50),
    ("B_SUPERVISOR", "B Supervisor", "B", "SUPERVISOR", 60),
    ("C_FINISHING", "C Finishing", "C", "FINISHING", 70),
    ("C_REACTION", "C Reaction", "C", "REACTION", 80),
    ("C_SUPERVISOR", "C Supervisor", "C", "SUPERVISOR", 90),
    ("D_FINISHING", "D Finishing", "D", "FINISHING", 100),
    ("D_REACTION", "D Reaction", "D", "REACTION", 110),
    ("D_SUPERVISOR", "D Supervisor", "D", "SUPERVISOR", 120),
)

GROUP_CODE_PATTERN = "^[A-Z][A-Z0-9_]{1,31}$"


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _ck(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    op.create_table(
        EMPLOYEES,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("employee_number", sa.Text(), nullable=True),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("employment_organization", sa.Text(), nullable=True),
        sa.Column("source_system", sa.Text(), nullable=False),
        sa.Column("external_source_id", sa.Text(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("shift", sa.Text(), nullable=True),
        sa.Column("functional_area", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{EMPLOYEES}")),
        sa.UniqueConstraint("employee_id", name=op.f(f"uq_{EMPLOYEES}_employee_id")),
        _ck(EMPLOYEES, "full_name", "btrim(full_name) <> '' AND char_length(full_name) <= 200"),
        _ck(
            EMPLOYEES,
            "employee_number",
            "employee_number IS NULL OR (btrim(employee_number) <> '' "
            "AND char_length(employee_number) <= 64)",
        ),
        _ck(
            EMPLOYEES,
            "employment_organization",
            "employment_organization IS NULL OR "
            "(btrim(employment_organization) <> '' "
            "AND char_length(employment_organization) <= 200)",
        ),
        _ck(EMPLOYEES, "source_system", f"source_system IN ({_in(SOURCE_SYSTEMS)})"),
        _ck(
            EMPLOYEES,
            "external_source_id",
            "external_source_id IS NULL OR "
            "(btrim(external_source_id) <> '' AND char_length(external_source_id) <= 200)",
        ),
        _ck(
            EMPLOYEES,
            "shift",
            f"shift IS NULL OR shift IN ({_in(SHIFTS)})",
        ),
        _ck(
            EMPLOYEES,
            "functional_area",
            "functional_area IS NULL OR "
            "(btrim(functional_area) <> '' AND char_length(functional_area) <= 64)",
        ),
        _ck(EMPLOYEES, "created_by", "btrim(created_by) <> ''"),
        _ck(EMPLOYEES, "updated_by", "btrim(updated_by) <> ''"),
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{EMPLOYEES}_active"),
        EMPLOYEES,
        ["active"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{EMPLOYEES}_source_system"),
        EMPLOYEES,
        ["source_system"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{EMPLOYEES}_full_name"),
        EMPLOYEES,
        ["full_name"],
        schema=DOCUMENTS,
    )
    op.execute(
        sa.text(
            f"""
            CREATE UNIQUE INDEX uq_{EMPLOYEES}_source_external
            ON {DOCUMENTS}.{EMPLOYEES} (source_system, external_source_id)
            WHERE external_source_id IS NOT NULL
            """
        )
    )

    op.create_table(
        GROUPS,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("shift", sa.Text(), nullable=False),
        sa.Column("function", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{GROUPS}")),
        sa.UniqueConstraint("code", name=op.f(f"uq_{GROUPS}_code")),
        _ck(GROUPS, "code", f"code ~ '{GROUP_CODE_PATTERN}'"),
        _ck(GROUPS, "name", "btrim(name) <> '' AND char_length(name) <= 200"),
        _ck(GROUPS, "shift", f"shift IN ({_in(SHIFTS)})"),
        _ck(GROUPS, "function", f"function IN ({_in(FUNCTIONS)})"),
        _ck(
            GROUPS,
            "description",
            "description IS NULL OR (btrim(description) <> '' AND char_length(description) <= 1000)",
        ),
        _ck(GROUPS, "display_order", "display_order >= 0"),
        _ck(GROUPS, "created_by", "btrim(created_by) <> ''"),
        _ck(GROUPS, "updated_by", "btrim(updated_by) <> ''"),
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{GROUPS}_active"),
        GROUPS,
        ["active"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{GROUPS}_shift_function"),
        GROUPS,
        ["shift", "function"],
        schema=DOCUMENTS,
    )

    op.create_table(
        MEMBERS,
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("group_id", sa.BigInteger(), nullable=False),
        sa.Column("employee_id", sa.BigInteger(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{MEMBERS}")),
        sa.ForeignKeyConstraint(
            ["group_id"],
            [f"{DOCUMENTS}.{GROUPS}.id"],
            name=op.f(f"fk_{MEMBERS}_group_id"),
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            [f"{DOCUMENTS}.{EMPLOYEES}.id"],
            name=op.f(f"fk_{MEMBERS}_employee_id"),
        ),
        sa.UniqueConstraint(
            "group_id",
            "employee_id",
            name=op.f(f"uq_{MEMBERS}_group_employee"),
        ),
        _ck(MEMBERS, "active_left", "(active = true AND left_at IS NULL) OR (active = false)"),
        _ck(MEMBERS, "created_by", "btrim(created_by) <> ''"),
        _ck(MEMBERS, "updated_by", "btrim(updated_by) <> ''"),
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{MEMBERS}_group_id"),
        MEMBERS,
        ["group_id"],
        schema=DOCUMENTS,
    )
    op.create_index(
        op.f(f"ix_{MEMBERS}_employee_id"),
        MEMBERS,
        ["employee_id"],
        schema=DOCUMENTS,
    )

    values = ",\n            ".join(
        f"('{code}', '{name}', '{shift}', '{function}', {order}, '{ACTOR}', '{ACTOR}')"
        for code, name, shift, function, order in SEED_GROUPS
    )
    op.execute(
        sa.text(
            f"""
            INSERT INTO {DOCUMENTS}.{GROUPS}
                (code, name, shift, function, display_order, created_by, updated_by)
            SELECT v.code, v.name, v.shift, v.function, v.display_order, v.created_by, v.updated_by
            FROM (VALUES
            {values}
            ) AS v (code, name, shift, function, display_order, created_by, updated_by)
            ON CONFLICT (code) DO NOTHING
            """
        )
    )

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
                "code": "documentControl.manageGroups",
                "module": "documentControl",
                "description": "Document Control: manageGroups",
            },
            {
                "code": "documentControl.manageRoster",
                "module": "documentControl",
                "description": "Document Control: manageRoster",
            },
        ],
    )
    grant_values = ",\n            ".join(
        f"('{role}', '{permission}')"
        for role in ("ADMIN", "DOCUMENT_CONTROL_ADMIN")
        for permission in PERMISSIONS
    )
    op.execute(
        sa.text(
            f"""
            INSERT INTO {CORE}.role_permissions (role_code, permission_code)
            SELECT v.role_code, v.permission_code
            FROM (VALUES
            {grant_values}
            ) AS v (role_code, permission_code)
            WHERE EXISTS (SELECT 1 FROM {CORE}.roles r WHERE r.code = v.role_code)
            ON CONFLICT DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM {DOCUMENTS}.{MEMBERS}) THEN
                    RAISE EXCEPTION 'Cannot downgrade: review group members exist';
                END IF;
                IF EXISTS (
                    SELECT 1 FROM {DOCUMENTS}.{EMPLOYEES}
                ) THEN
                    RAISE EXCEPTION 'Cannot downgrade: review employees exist';
                END IF;
            END
            $$
            """
        )
    )
    codes = ", ".join(f"'{code}'" for code in PERMISSIONS)
    op.execute(sa.text(f"DELETE FROM {CORE}.role_permissions WHERE permission_code IN ({codes})"))
    op.execute(sa.text(f"DELETE FROM {CORE}.permissions WHERE code IN ({codes})"))
    op.drop_table(MEMBERS, schema=DOCUMENTS)
    op.drop_table(GROUPS, schema=DOCUMENTS)
    op.drop_table(EMPLOYEES, schema=DOCUMENTS)
