"""document control employee first/last name parts

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-15 17:00:00

Additive:
- first_name, last_name on documents.review_employees
- original_imported_name for traceability
- name_origin / name_parse_status for sync + review flags

Backfills from existing full_name using LAST, FIRST parsing when unambiguous.
Does not rewrite assignment snapshots. Does not change OperatorHub.
"""

# ruff: noqa: S608, E501

from __future__ import annotations

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039"
down_revision: str | Sequence[str] | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
EMPLOYEES = "review_employees"
NAME_ORIGINS = ("operatorhub", "manual", "parsed")
PARSE_STATUSES = ("ok", "needs_review")

_COMMA_SPLIT_RE = re.compile(r"\s*,\s*")
_WHITESPACE_RE = re.compile(r"\s+")
_SUFFIXES = frozenset({"jr", "jr.", "sr", "sr.", "ii", "iii", "iv", "v", "2nd", "3rd", "4th"})
_LOWER_PARTICLES = frozenset({"da", "de", "del", "della", "di", "du", "la", "le", "van", "von"})
_ACRONYMS = frozenset({"http", "https", "api", "sql", "hr", "it", "qa", "ehs", "sop"})


def _title_token(token: str, *, is_first: bool, previous_particle: bool) -> str:
    if not token:
        return token
    lower = token.lower()
    core = lower.rstrip(".")
    if core in _SUFFIXES or lower in _SUFFIXES:
        if core in {"ii", "iii", "iv", "v"}:
            return core.upper()
        if lower.endswith(".") and len(core) <= 2:
            return core.title() + "."
        return core.title()
    if len(token) == 1:
        return token.upper()
    if len(token) == 2 and token[1] == ".":
        return token[0].upper() + "."
    if lower in _LOWER_PARTICLES and (previous_particle or not is_first):
        return lower
    if (token.isupper() or token.islower()) and lower.startswith("mc") and len(lower) > 2:
        return "Mc" + lower[2:].capitalize()
    if (token.isupper() or token.islower()) and lower.startswith("mac") and len(lower) > 3:
        return "Mac" + lower[3:].capitalize()
    if token.isupper() and lower in _ACRONYMS:
        return token
    if token.isupper() or token.islower():
        return token.capitalize()
    return token[0].upper() + token[1:]


def _title_word(word: str, *, is_first: bool) -> str:
    bits = re.split(r"([-'])", word)
    out: list[str] = []
    token_index = 0
    for bit in bits:
        if bit in {"-", "'"}:
            out.append(bit)
            continue
        out.append(
            _title_token(
                bit,
                is_first=is_first and token_index == 0,
                previous_particle=bool(out),
            )
        )
        token_index += 1
    return "".join(out)


def _title_case(value: str) -> str:
    text = _WHITESPACE_RE.sub(" ", value.strip())
    if not text:
        return ""
    return " ".join(_title_word(word, is_first=index == 0) for index, word in enumerate(text.split(" ")))


def _parse_full_name(raw: str) -> tuple[str | None, str | None, str, str]:
    """Return first, last, status, full_name."""
    original = _WHITESPACE_RE.sub(" ", (raw or "").strip())
    if not original:
        return None, None, "needs_review", original
    if original.count(",") == 0:
        return None, None, "needs_review", original
    if original.count(",") > 1:
        return None, None, "needs_review", original
    last_raw, first_raw = _COMMA_SPLIT_RE.split(original, maxsplit=1)
    last_raw = last_raw.strip()
    first_raw = first_raw.strip()
    if not last_raw or not first_raw:
        return None, None, "needs_review", original
    first = _title_case(first_raw)
    last = _title_case(last_raw)
    full = _WHITESPACE_RE.sub(" ", f"{first} {last}").strip()
    return first, last, "ok", full


def upgrade() -> None:
    op.add_column(
        EMPLOYEES,
        sa.Column("first_name", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        EMPLOYEES,
        sa.Column("last_name", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        EMPLOYEES,
        sa.Column("original_imported_name", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        EMPLOYEES,
        sa.Column("name_origin", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        EMPLOYEES,
        sa.Column("name_parse_status", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )

    op.create_check_constraint(
        "ck_review_employees_first_name_len",
        EMPLOYEES,
        "first_name IS NULL OR char_length(btrim(first_name)) BETWEEN 1 AND 100",
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        "ck_review_employees_last_name_len",
        EMPLOYEES,
        "last_name IS NULL OR char_length(btrim(last_name)) BETWEEN 1 AND 100",
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        "ck_review_employees_original_imported_name_len",
        EMPLOYEES,
        "original_imported_name IS NULL OR char_length(btrim(original_imported_name)) BETWEEN 1 AND 200",
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        "ck_review_employees_name_origin",
        EMPLOYEES,
        "name_origin IS NULL OR name_origin IN ('operatorhub', 'manual', 'parsed')",
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        "ck_review_employees_name_parse_status",
        EMPLOYEES,
        "name_parse_status IS NULL OR name_parse_status IN ('ok', 'needs_review')",
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_review_employees_first_name",
        EMPLOYEES,
        ["first_name"],
        unique=False,
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_review_employees_last_name",
        EMPLOYEES,
        ["last_name"],
        unique=False,
        schema=DOCUMENTS,
    )

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(f"SELECT id, full_name FROM {DOCUMENTS}.{EMPLOYEES} ORDER BY id")
    ).fetchall()
    for row_id, full_name in rows:
        first, last, status, new_full = _parse_full_name(full_name or "")
        bind.execute(
            sa.text(
                f"""
                UPDATE {DOCUMENTS}.{EMPLOYEES}
                SET first_name = :first_name,
                    last_name = :last_name,
                    original_imported_name = :original,
                    name_origin = CASE
                        WHEN :status = 'ok' THEN 'parsed'
                        ELSE NULL
                    END,
                    name_parse_status = :status,
                    full_name = CASE
                        WHEN :status = 'ok' THEN :new_full
                        ELSE full_name
                    END
                WHERE id = :id
                """
            ),
            {
                "id": row_id,
                "first_name": first,
                "last_name": last,
                "original": (full_name or "").strip() or None,
                "status": status,
                "new_full": new_full,
            },
        )


def downgrade() -> None:
    op.drop_index("ix_review_employees_last_name", table_name=EMPLOYEES, schema=DOCUMENTS)
    op.drop_index("ix_review_employees_first_name", table_name=EMPLOYEES, schema=DOCUMENTS)
    op.drop_constraint(
        "ck_review_employees_name_parse_status", EMPLOYEES, schema=DOCUMENTS, type_="check"
    )
    op.drop_constraint(
        "ck_review_employees_name_origin", EMPLOYEES, schema=DOCUMENTS, type_="check"
    )
    op.drop_constraint(
        "ck_review_employees_original_imported_name_len",
        EMPLOYEES,
        schema=DOCUMENTS,
        type_="check",
    )
    op.drop_constraint(
        "ck_review_employees_last_name_len", EMPLOYEES, schema=DOCUMENTS, type_="check"
    )
    op.drop_constraint(
        "ck_review_employees_first_name_len", EMPLOYEES, schema=DOCUMENTS, type_="check"
    )
    op.drop_column(EMPLOYEES, "name_parse_status", schema=DOCUMENTS)
    op.drop_column(EMPLOYEES, "name_origin", schema=DOCUMENTS)
    op.drop_column(EMPLOYEES, "original_imported_name", schema=DOCUMENTS)
    op.drop_column(EMPLOYEES, "last_name", schema=DOCUMENTS)
    op.drop_column(EMPLOYEES, "first_name", schema=DOCUMENTS)
