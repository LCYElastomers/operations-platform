"""DOCCTRL-020: department administration rules, permissions and API."""

import datetime as dt
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Connection, Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.audit.models import AuditEvent
from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.reference import DEPARTMENTS
from app.documents.schemas import DepartmentCreate, DepartmentUpdate
from app.documents.service import (
    Actor,
    DepartmentNotFoundError,
    DepartmentRuleError,
    create_department,
    deactivate_department,
    list_department_reference,
    list_departments,
    normalize_department_code,
    reactivate_department,
    update_department,
)
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
MIGRATION_0022 = next(
    (Path(__file__).parents[1] / "alembic" / "versions").glob(
        "*-0022_document_control_department_description.py"
    )
)


def test_normalize_department_code() -> None:
    assert normalize_department_code(" prod ") == "PROD"
    with pytest.raises(DepartmentRuleError) as missing:
        normalize_department_code("  ")
    assert missing.value.error == "code_required"
    with pytest.raises(DepartmentRuleError) as invalid:
        normalize_department_code("prod!")
    assert invalid.value.error == "code_invalid"


def test_department_description_migration_is_additive() -> None:
    source = MIGRATION_0022.read_text(encoding="utf-8")
    assert 'revision: str = "0022"' in source
    assert 'down_revision: str | Sequence[str] | None = "0021"' in source
    assert "add_column" in source
    assert "description" in source
    assert "INSERT INTO" not in source.upper()
    assert "PROD" not in source


def test_seeded_department_codes_preserved_in_reference() -> None:
    assert [code for code, _, _ in DEPARTMENTS] == [
        "PROD",
        "QUAL",
        "MAINT",
        "ENV",
        "LAB",
        "SAFE",
        "ENG",
        "IT",
    ]


def test_mutations_require_admin_permission() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW, P.DOCUMENT_CONTROL_EDIT
    )
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/documents/departments",
                json={"name": "X", "code": "XX"},
                headers=HEADERS,
            ).status_code
            == 403
        )
        assert (
            client.patch(
                "/api/v1/documents/departments/1",
                json={"name": "X", "displayOrder": 1},
                headers=HEADERS,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/documents/departments/1/deactivate", headers=HEADERS
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/documents/departments/1/reactivate", headers=HEADERS
            ).status_code
            == 403
        )
        assert (
            client.get("/api/v1/documents/departments?active=inactive").status_code == 403
        )
    app.dependency_overrides.clear()


def test_quality_safety_paths_unaffected_by_documents_router() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/quality/cost/records").status_code == 401


@pytest.fixture
def connection(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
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


@pytest.fixture
def app(maker: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    application = create_app()
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(module, "get_sessionmaker"):
            monkeypatch.setattr(module, "get_sessionmaker", lambda m=maker: m)
    application.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, environment="test", session_cookie_secure=False
    )
    return application


@requires_postgres
def test_department_lifecycle_and_audit(db_session: Session) -> None:
    actor = Actor("00000000-0000-4000-8000-000000000001", dt.datetime.now(dt.UTC))
    before = list_departments(db_session, include_inactive=True, active="all")
    seeded = {row.code for row in before.departments}
    assert {"PROD", "QUAL", "IT"} <= seeded

    created = create_department(
        db_session,
        DepartmentCreate(
            name="Packaging", code="pack", description=" Temp area ", display_order=90
        ),
        actor,
    )
    db_session.commit()
    assert created.code == "PACK"
    assert created.description == "Temp area"
    assert created.active is True

    with pytest.raises(DepartmentRuleError) as duplicate:
        create_department(
            db_session,
            DepartmentCreate(name="Packaging 2", code="PACK", display_order=91),
            actor,
        )
    assert duplicate.value.error == "code_duplicate"
    db_session.rollback()

    with pytest.raises(DepartmentRuleError) as blank:
        create_department(db_session, DepartmentCreate(name="  ", code="ZZ"), actor)
    assert blank.value.error == "name_required"
    db_session.rollback()

    updated = update_department(
        db_session,
        created.id,
        DepartmentUpdate(name="Packaging Ops", description=None, display_order=91),
        actor,
    )
    db_session.commit()
    assert updated.name == "Packaging Ops"
    assert updated.description is None
    assert updated.code == "PACK"

    inactive = deactivate_department(db_session, created.id, actor)
    db_session.commit()
    assert inactive.active is False
    active_only = list_department_reference(db_session)
    assert all(row.code != "PACK" for row in active_only.departments)
    all_rows = list_departments(db_session, active="all", q="pack")
    assert any(row.code == "PACK" and not row.active for row in all_rows.departments)

    active_again = reactivate_department(db_session, created.id, actor)
    db_session.commit()
    assert active_again.active is True
    assert active_again.id == created.id

    with pytest.raises(DepartmentNotFoundError):
        update_department(
            db_session, 9_999_999, DepartmentUpdate(name="Nope", display_order=1), actor
        )
    db_session.rollback()

    events = list(
        db_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.entity_type == "documents.department")
            .where(AuditEvent.entity_key == f"departments/{created.id}")
            .order_by(AuditEvent.id)
        )
    )
    assert len(events) >= 3
    assert events[0].action == "create"
    assert events[0].new_value is not None and events[0].old_value is None
    assert any(event.action == "update" for event in events[1:])
    still = {row.code for row in list_departments(db_session, active="all").departments}
    assert seeded <= still


@requires_postgres
def test_department_admin_http_flow(app: FastAPI) -> None:
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW, P.DOCUMENT_CONTROL_ADMIN
    )
    with TestClient(app) as client:
        listed = client.get("/api/v1/documents/departments?active=all")
        assert listed.status_code == 200
        assert len(listed.json()["departments"]) >= 8

        created = client.post(
            "/api/v1/documents/departments",
            json={"name": "Utilities", "code": "UTIL", "displayOrder": 80},
            headers=HEADERS,
        )
        assert created.status_code == 201, created.text
        dept_id = created.json()["id"]
        assert created.json()["code"] == "UTIL"

        patched = client.patch(
            f"/api/v1/documents/departments/{dept_id}",
            json={
                "name": "Site Utilities",
                "description": "Power and water",
                "displayOrder": 81,
            },
            headers=HEADERS,
        )
        assert patched.status_code == 200
        assert patched.json()["name"] == "Site Utilities"
        assert patched.json()["code"] == "UTIL"

        off = client.post(
            f"/api/v1/documents/departments/{dept_id}/deactivate",
            headers=HEADERS,
        )
        assert off.status_code == 200 and off.json()["active"] is False

        reference = client.get("/api/v1/documents/departments/reference")
        assert reference.status_code == 200
        assert all(row["code"] != "UTIL" for row in reference.json()["departments"])

        on = client.post(
            f"/api/v1/documents/departments/{dept_id}/reactivate",
            headers=HEADERS,
        )
        assert on.status_code == 200 and on.json()["active"] is True

        dup = client.post(
            "/api/v1/documents/departments",
            json={"name": "Utilities 2", "code": "util"},
            headers=HEADERS,
        )
        assert dup.status_code == 422
        assert dup.json()["detail"]["error"] == "code_duplicate"
        assert dup.json()["detail"]["field"] == "code"

    app.dependency_overrides.clear()
