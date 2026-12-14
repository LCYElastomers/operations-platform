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
WRITE_PRIVILEGES = ("INSERT", "UPDATE", "DELETE", "TRUNCATE")
HTTPS_RE = re.compile(r"^https://", re.I)
SOURCE_ID_PREFIX = "operatorhub:"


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


def source_id_for_uuid(sop_id: str) -> str:
    return f"{SOURCE_ID_PREFIX}{sop_id}"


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


def assert_read_only_session(connection: Connection) -> None:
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

    for table in REQUIRED_TABLES:
        can_select = connection.execute(
            text("SELECT has_table_privilege(current_user, :rel, 'SELECT')"),
            {"rel": f'"{table}"'},
        ).scalar()
        if not can_select:
            raise OperatorHubSourceError(
                "operatorhub_select_denied",
                f'SELECT privilege required on "{table}".',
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
def source_connection(*, url: str | None = None) -> Iterator[Connection]:
    engine = create_source_engine(url)
    try:
        with engine.connect() as connection:
            # Read-only transaction posture for this session.
            connection.execute(text("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"))
            assert_read_only_session(connection)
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
