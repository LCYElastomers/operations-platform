"""Employee first/last name parsing and roster compatibility."""

from __future__ import annotations

from pathlib import Path

import pytest
from postgres_support import requires_postgres
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.documents.name_util import (
    compose_full_name,
    names_from_operatorhub,
    parse_last_comma_first,
    title_case_name_part,
)
from app.documents.roster_service import create_employee, list_employees, update_employee
from app.documents.schemas import ReviewEmployeeCreate, ReviewEmployeeUpdate
from app.documents.service import Actor
import datetime as dt
from collections.abc import Iterator
from sqlalchemy.engine import Connection

VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION_0039 = next(VERSIONS.glob("*-0039_document_control_employee_name_parts.py"))


def test_migration_0039_is_additive() -> None:
    source = MIGRATION_0039.read_text(encoding="utf-8")
    assert 'revision: str = "0039"' in source
    assert 'down_revision: str | Sequence[str] | None = "0038"' in source
    assert "first_name" in source
    assert "last_name" in source
    assert "original_imported_name" in source


@pytest.mark.parametrize(
    ("raw", "first", "last", "full", "status"),
    [
        ("ADAMS, ROBERT", "Robert", "Adams", "Robert Adams", "ok"),
        ("ANDERSON, MARIANNE W.", "Marianne W.", "Anderson", "Marianne W. Anderson", "ok"),
        ("OPPENHEIMER III, WILL", "Will", "Oppenheimer III", "Will Oppenheimer III", "ok"),
        ("VAN DYKE, ANNE-MARIE", "Anne-Marie", "Van Dyke", "Anne-Marie Van Dyke", "ok"),
        ("Robert Adams", None, None, "Robert Adams", "needs_review"),
        ("ADAMS, ROBERT, JR", None, None, "ADAMS, ROBERT, JR", "needs_review"),
        ("", None, None, "", "needs_review"),
    ],
)
def test_parse_last_comma_first(
    raw: str, first: str | None, last: str | None, full: str, status: str
) -> None:
    parsed = parse_last_comma_first(raw)
    assert parsed.status == status
    assert parsed.first_name == first
    assert parsed.last_name == last
    assert parsed.full_name == full


def test_names_from_operatorhub_prefers_structured_fields() -> None:
    parsed = names_from_operatorhub(
        first_name="MARIANNE W.",
        last_name="ANDERSON",
        display_name="ANDERSON, MARIANNE W.",
        preferred_name=None,
    )
    assert parsed.status == "ok"
    assert parsed.first_name == "Marianne W."
    assert parsed.last_name == "Anderson"
    assert parsed.full_name == "Marianne W. Anderson"
    assert parsed.original == "ANDERSON, MARIANNE W."


def test_names_from_operatorhub_preferred_name() -> None:
    parsed = names_from_operatorhub(
        first_name="Robert",
        last_name="Fitzgerald",
        display_name="Bobby",
        preferred_name="Bobby",
    )
    assert parsed.full_name == "Bobby Fitzgerald"
    assert parsed.first_name == "Bobby"


def test_title_case_mcbride() -> None:
    assert title_case_name_part("MCBRIDE") == "McBride"
    assert compose_full_name("Brian O.", "McBride") == "Brian O. McBride"


@pytest.fixture
def connection(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as conn:
        transaction = conn.begin()
        yield conn
        transaction.rollback()


@pytest.fixture
def maker(connection: Connection) -> sessionmaker[Session]:
    return sessionmaker(bind=connection, join_transaction_mode="create_savepoint")


@pytest.fixture
def db_session(maker: sessionmaker[Session]) -> Iterator[Session]:
    session = maker()
    try:
        yield session
    finally:
        session.close()


def _actor() -> Actor:
    return Actor(actor_id="00000000-0000-4000-8000-000000000301", now=dt.datetime.now(dt.UTC))


@requires_postgres
def test_roster_create_update_and_search_by_parts(db_session: Session) -> None:
    actor = _actor()
    created = create_employee(
        db_session,
        ReviewEmployeeCreate(
            first_name="ada",
            last_name="lovelace",
            source_system="MANUAL",
            employee_number="N-ADA",
        ),
        actor,
    )
    assert created.first_name == "Ada"
    assert created.last_name == "Lovelace"
    assert created.full_name == "Ada Lovelace"
    assert created.name_origin == "manual"

    # Legacy full_name-only payload still works.
    legacy = create_employee(
        db_session,
        ReviewEmployeeCreate(
            full_name="ADAMS, ROBERT",
            source_system="MANUAL",
            employee_number="N-BOB",
        ),
        actor,
    )
    assert legacy.first_name == "Robert"
    assert legacy.last_name == "Adams"
    assert legacy.full_name == "Robert Adams"

    updated = update_employee(
        db_session,
        created.id,
        ReviewEmployeeUpdate(first_name="Augusta", last_name="Lovelace"),
        actor,
    )
    assert updated.full_name == "Augusta Lovelace"
    assert updated.name_origin == "manual"

    found = list_employees(db_session, active="active", q="augusta")
    assert any(row.id == created.id for row in found.employees)
    found_last = list_employees(db_session, active="active", q="adams")
    assert any(row.id == legacy.id for row in found_last.employees)


@requires_postgres
def test_quality_safety_isolation_unchanged_for_names() -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as client:
        assert client.get("/api/v1/quality/cost/records").status_code == 401
        assert client.get("/api/v1/safety/observations").status_code in {401, 404}
