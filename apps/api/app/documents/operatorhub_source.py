"""Read-only OperatorHub (operator_exam) source access for Document Control.

SELECT-only. Never writes to operator_exam. Refuses writable application roles
and any connection that retains INSERT/UPDATE/DELETE on Sop tables.
"""

from __future__ import annotations

import datetime as dt
import re
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator
from urllib.parse import unquote

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Connection, Engine, make_url

from app.core.config import get_settings

ALLOWED_DATABASE = "operator_exam"
REQUIRED_SOURCE_USER = "operations_platform_oh_readonly"
FORBIDDEN_USERS = frozenset({"operator_exam_app"})
REQUIRED_TABLES = ("Sop", "SopPlantArea", "PlantArea")
# DOCCTRL-090C roster import — SELECT only. PlantArea already granted for SOPs;
# Employee is the additional minimum grant (see provision_operatorhub_readonly.sql).
EMPLOYEE_REQUIRED_TABLES = ("Employee",)
WRITE_PRIVILEGES = ("INSERT", "UPDATE", "DELETE", "TRUNCATE")
HTTPS_RE = re.compile(r"^https://", re.I)
SOURCE_ID_PREFIX = "operatorhub:"
EMPLOYEE_SOURCE_ID_PREFIX = "operatorhub-employee:"


class OperatorHubSourceError(ValueError):
    def __init__(self, error: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class OperatorHubSopRow:
    id: str
    number: str
    title: str | None
    revision: str | None
    review_frequency_days: int | None
    due_next: dt.date | None
    sharepoint_url: str | None
    is_active: bool
    is_archived: bool
    plant_area_codes: tuple[str, ...]
    imported_area: str | None
    job_position: str | None

    @property
    def source_id(self) -> str:
        return f"{SOURCE_ID_PREFIX}{self.id}"


@dataclass(frozen=True)
class OperatorHubEmployeeRow:
    """SELECT-only OperatorHub Employee projection for roster import."""

    id: str
    employee_number: str
    first_name: str
    last_name: str
    display_name: str | None
    preferred_name: str | None
    email: str | None
    shift: str | None
    team: str | None
    production_area: str | None
    employee_type: str | None
    employment_status: str | None
    job_title: str | None
    title_description: str | None
    department: str | None
    is_active: bool
    is_archived: bool

    @property
    def source_id(self) -> str:
        return f"{EMPLOYEE_SOURCE_ID_PREFIX}{self.id}"

    @property
    def full_name(self) -> str:
        preferred = (self.preferred_name or "").strip()
        display = (self.display_name or "").strip()
        if preferred:
            last = (self.last_name or "").strip()
            return f"{preferred} {last}".strip() or preferred
        if display:
            return display
        first = (self.first_name or "").strip()
        last = (self.last_name or "").strip()
        return f"{first} {last}".strip() or self.employee_number


def source_id_for_uuid(sop_id: str) -> str:
    return f"{SOURCE_ID_PREFIX}{sop_id}"


def employee_source_id_for_uuid(employee_id: str) -> str:
    return f"{EMPLOYEE_SOURCE_ID_PREFIX}{employee_id}"


_SHIFT_LETTER_RE = re.compile(r"\b([ABCD])\b", re.I)
_INACTIVE_EMPLOYMENT = frozenset(
    {
        "TERMINATED",
        "INACTIVE",
        "SEPARATED",
        "RESIGNED",
        "RETIRED",
        "ARCHIVED",
    }
)


def map_employee_shift(row: OperatorHubEmployeeRow) -> str | None:
    """Map OperatorHub shift/team to Document Control A–D. Incomplete → None."""
    for raw in (row.shift, row.team):
        if not raw:
            continue
        text = raw.strip().upper()
        if not text:
            continue
        if text in {"A", "B", "C", "D"}:
            return text
        if text.startswith("SHIFT ") and text[-1:] in {"A", "B", "C", "D"}:
            return text[-1]
        if text.startswith("TEAM ") and text[-1:] in {"A", "B", "C", "D"}:
            return text[-1]
        match = _SHIFT_LETTER_RE.search(text)
        if match:
            return match.group(1).upper()
    return None


def map_employee_function(row: OperatorHubEmployeeRow) -> str | None:
    """Map to FINISHING | REACTION | SUPERVISOR. Incomplete → None (no forced group)."""
    employee_type = (row.employee_type or "").strip().upper()
    if "SUPERVISOR" in employee_type:
        return "SUPERVISOR"

    production_area = (row.production_area or "").strip().upper()
    if "REACTION" in production_area:
        return "REACTION"
    if "FINISH" in production_area:
        return "FINISHING"

    blob = " ".join(
        part
        for part in (
            row.job_title,
            row.title_description,
            row.department,
            row.employee_type,
        )
        if part
    ).upper()
    if "SUPERVISOR" in blob or "FOREMAN" in blob:
        return "SUPERVISOR"
    if "REACTION" in blob:
        return "REACTION"
    if "FINISH" in blob:
        return "FINISHING"
    return None


def employee_is_active_in_source(row: OperatorHubEmployeeRow) -> bool:
    if row.is_archived or not row.is_active:
        return False
    status = (row.employment_status or "").strip().upper()
    if status in _INACTIVE_EMPLOYMENT:
        return False
    return True


def proposed_review_group_code(shift: str | None, function: str | None) -> str | None:
    """Propose ``{shift}_{FUNCTION}`` only when both parts are present."""
    if not shift or not function:
        return None
    return f"{shift}_{function}"


def _strip_prisma_schema(url: str) -> str:
    parsed = make_url(url)
    query = dict(parsed.query)
    query.pop("schema", None)
    driver = parsed.drivername
    if driver == "postgresql":
        driver = "postgresql+psycopg"
    cleaned = URL.create(
        drivername=driver,
        username=parsed.username,
        password=parsed.password,
        host=parsed.host,
        port=parsed.port,
        database=parsed.database,
        query=query,
    )
    return cleaned.render_as_string(hide_password=False)


def configured_source_url() -> str:
    settings = get_settings()
    secret = settings.operatorhub_database_url
    if secret is None:
        raise OperatorHubSourceError(
            "operatorhub_source_unconfigured",
            "Set OPERATORHUB_DATABASE_URL to a dedicated SELECT-only "
            "PostgreSQL role on operator_exam.",
            status_code=503,
        )
    return secret.get_secret_value()


def assert_source_identity(url: str) -> URL:
    parsed = make_url(url)
    if parsed.database != ALLOWED_DATABASE:
        raise OperatorHubSourceError(
            "operatorhub_source_refused",
            f"OperatorHub source must be database {ALLOWED_DATABASE!r}.",
            status_code=503,
        )
    if parsed.database in {"operations_platform", "operations_platform_dev"}:
        raise OperatorHubSourceError(
            "operatorhub_source_refused",
            "OperatorHub source must not target Operations Platform databases.",
            status_code=503,
        )
    username = (parsed.username or "").casefold()
    if username in {name.casefold() for name in FORBIDDEN_USERS}:
        raise OperatorHubSourceError(
            "operatorhub_writable_role_refused",
            "Refusing writable OperatorHub application account; "
            f"use {REQUIRED_SOURCE_USER}.",
            status_code=503,
        )
    if username != REQUIRED_SOURCE_USER.casefold():
        raise OperatorHubSourceError(
            "operatorhub_source_user_refused",
            f"OperatorHub source must use role {REQUIRED_SOURCE_USER!r} "
            f"(got {parsed.username!r}).",
            status_code=503,
        )
    return parsed


def _table_privileges(connection: Connection, table: str) -> set[str]:
    rows = connection.execute(
        text(
            """
            SELECT privilege_type
            FROM information_schema.role_table_grants
            WHERE table_schema = 'public'
              AND table_name = :table
              AND grantee = current_user
            """
        ),
        {"table": table},
    ).scalars()
    return set(rows)


def assert_read_only_session(
    connection: Connection,
    *,
    tables: tuple[str, ...] = REQUIRED_TABLES,
) -> None:
    who = connection.execute(text("SELECT current_user, current_database()")).one()
    current_user, current_database = who[0], who[1]
    if current_database != ALLOWED_DATABASE:
        raise OperatorHubSourceError(
            "operatorhub_source_refused",
            f"Connected database {current_database!r} is not {ALLOWED_DATABASE!r}.",
            status_code=503,
        )
    if current_user.casefold() in {name.casefold() for name in FORBIDDEN_USERS}:
        raise OperatorHubSourceError(
            "operatorhub_writable_role_refused",
            "Connected role is a writable OperatorHub application account.",
            status_code=503,
        )
    if current_user.casefold() != REQUIRED_SOURCE_USER.casefold():
        raise OperatorHubSourceError(
            "operatorhub_source_user_refused",
            f"Connected role must be {REQUIRED_SOURCE_USER!r} "
            f"(got {current_user!r}).",
            status_code=503,
        )

    for table in tables:
        can_select = connection.execute(
            text("SELECT has_table_privilege(current_user, :rel, 'SELECT')"),
            {"rel": f'"{table}"'},
        ).scalar()
        if not can_select:
            raise OperatorHubSourceError(
                "operatorhub_select_denied",
                f'SELECT privilege required on "{table}". '
                "Ask a DBA to grant SELECT for operations_platform_oh_readonly "
                "(see scripts/sql/provision_operatorhub_readonly.sql). "
                "Document Control does not expand OperatorHub permissions automatically.",
                status_code=503,
            )
        for priv in WRITE_PRIVILEGES:
            can_write = connection.execute(
                text("SELECT has_table_privilege(current_user, :rel, :priv)"),
                {"rel": f'"{table}"', "priv": priv},
            ).scalar()
            if can_write:
                raise OperatorHubSourceError(
                    "operatorhub_write_privilege_detected",
                    f'Role {current_user!r} has {priv} on "{table}"; '
                    "Document Control requires a SELECT-only source role.",
                    status_code=503,
                )

        # Defense in depth: information_schema grants when present.
        grants = _table_privileges(connection, table)
        if grants & set(WRITE_PRIVILEGES):
            raise OperatorHubSourceError(
                "operatorhub_write_privilege_detected",
                f'Role {current_user!r} retains write grants on "{table}".',
                status_code=503,
            )


def create_source_engine(url: str | None = None) -> Engine:
    raw = url if url is not None else configured_source_url()
    assert_source_identity(raw)
    return create_engine(_strip_prisma_schema(raw), pool_pre_ping=True)


@contextmanager
def source_connection(
    *,
    url: str | None = None,
    tables: tuple[str, ...] = REQUIRED_TABLES,
) -> Iterator[Connection]:
    engine = create_source_engine(url)
    try:
        with engine.connect() as connection:
            # Read-only transaction posture for this session.
            connection.execute(text("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"))
            assert_read_only_session(connection, tables=tables)
            yield connection
            connection.rollback()
    finally:
        engine.dispose()


def _pick_sharepoint_url(share_point_url: str | None, document_path: str | None) -> str | None:
    for candidate in (share_point_url, document_path):
        if candidate is None:
            continue
        text_value = unquote(candidate).strip()
        if text_value:
            return text_value
    return None


def extract_sops(*, url: str | None = None) -> list[OperatorHubSopRow]:
    """SELECT-only SOP metadata extraction. Never invents revisions."""
    query = text(
        """
        SELECT
          s."id"::text AS id,
          s."number" AS number,
          s."title" AS title,
          s."revision" AS revision,
          s."reviewFrequencyDays" AS review_frequency_days,
          (s."dueNext")::date AS due_next,
          s."sharePointUrl" AS share_point_url,
          s."documentPath" AS document_path,
          s."isActive" AS is_active,
          s."isArchived" AS is_archived,
          s."importedArea" AS imported_area,
          s."jobPosition" AS job_position,
          coalesce(
            (
              SELECT string_agg(pa."code", ',' ORDER BY pa."code")
              FROM "SopPlantArea" spa
              JOIN "PlantArea" pa ON pa."id" = spa."plantAreaId"
              WHERE spa."sopId" = s."id"
            ),
            ''
          ) AS plant_area_codes
        FROM "Sop" s
        ORDER BY s."number"
        """
    )
    rows: list[OperatorHubSopRow] = []
    with source_connection(url=url) as connection:
        for row in connection.execute(query).mappings():
            revision = (row["revision"] or "").strip() or None
            title = (row["title"] or "").strip() or None
            plant = tuple(
                code
                for code in (row["plant_area_codes"] or "").split(",")
                if code.strip()
            )
            rows.append(
                OperatorHubSopRow(
                    id=str(row["id"]),
                    number=str(row["number"] or "").strip(),
                    title=title,
                    revision=revision,
                    review_frequency_days=row["review_frequency_days"],
                    due_next=row["due_next"],
                    sharepoint_url=_pick_sharepoint_url(
                        row["share_point_url"], row["document_path"]
                    ),
                    is_active=bool(row["is_active"]),
                    is_archived=bool(row["is_archived"]),
                    plant_area_codes=plant,
                    imported_area=(row["imported_area"] or None),
                    job_position=(row["job_position"] or None),
                )
            )
    return rows


def sharepoint_url_is_https(url: str | None) -> bool:
    if not url:
        return False
    return bool(HTTPS_RE.match(url.strip()))


def extract_employees(*, url: str | None = None) -> list[OperatorHubEmployeeRow]:
    """SELECT-only Employee extraction for Document Control roster import."""
    query = text(
        """
        SELECT
          e."id"::text AS id,
          e."employeeNumber" AS employee_number,
          e."firstName" AS first_name,
          e."lastName" AS last_name,
          e."displayName" AS display_name,
          e."preferredName" AS preferred_name,
          e."email" AS email,
          e."shift" AS shift,
          e."team" AS team,
          e."productionArea"::text AS production_area,
          e."employeeType"::text AS employee_type,
          e."employmentStatus"::text AS employment_status,
          e."jobTitle" AS job_title,
          e."titleDescription" AS title_description,
          e."department" AS department,
          e."isActive" AS is_active,
          e."isArchived" AS is_archived
        FROM "Employee" e
        ORDER BY e."employeeNumber"
        """
    )
    rows: list[OperatorHubEmployeeRow] = []
    with source_connection(url=url, tables=EMPLOYEE_REQUIRED_TABLES) as connection:
        for row in connection.execute(query).mappings():
            number = str(row["employee_number"] or "").strip()
            raw_email = str(row["email"]).strip() if row["email"] else None
            rows.append(
                OperatorHubEmployeeRow(
                    id=str(row["id"]),
                    employee_number=number,
                    first_name=str(row["first_name"] or "").strip(),
                    last_name=str(row["last_name"] or "").strip(),
                    display_name=(str(row["display_name"]).strip() if row["display_name"] else None),
                    preferred_name=(
                        str(row["preferred_name"]).strip() if row["preferred_name"] else None
                    ),
                    email=raw_email or None,
                    shift=(str(row["shift"]).strip() if row["shift"] else None),
                    team=(str(row["team"]).strip() if row["team"] else None),
                    production_area=(
                        str(row["production_area"]).strip() if row["production_area"] else None
                    ),
                    employee_type=(
                        str(row["employee_type"]).strip() if row["employee_type"] else None
                    ),
                    employment_status=(
                        str(row["employment_status"]).strip()
                        if row["employment_status"]
                        else None
                    ),
                    job_title=(str(row["job_title"]).strip() if row["job_title"] else None),
                    title_description=(
                        str(row["title_description"]).strip()
                        if row["title_description"]
                        else None
                    ),
                    department=(str(row["department"]).strip() if row["department"] else None),
                    is_active=bool(row["is_active"]),
                    is_archived=bool(row["is_archived"]),
                )
            )
    return rows
