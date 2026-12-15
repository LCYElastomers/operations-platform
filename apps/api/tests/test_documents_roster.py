"""DOCCTRL-085: review employee roster and assignment groups."""

from __future__ import annotations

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
from app.documents.reference import SEED_REVIEW_GROUPS
from app.documents.roster_service import (
    EmployeeNotFoundError,
    RosterRuleError,
    add_group_member,
    create_employee,
    create_group,
    deactivate_employee,
    deactivate_group,
    get_group,
    list_employees,
    list_groups,
    reactivate_employee,
    reactivate_group,
    remove_group_member,
    update_employee,
    update_group,
)
from app.documents.schemas import (
    ReviewEmployeeCreate,
    ReviewEmployeeUpdate,
    ReviewGroupCreate,
    ReviewGroupMemberAdd,
    ReviewGroupUpdate,
)
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION_0032 = next(VERSIONS.glob("*-0032_document_control_review_roster.py"))


def test_seed_review_groups_match_reference_and_migration() -> None:
    source = MIGRATION_0032.read_text(encoding="utf-8")
    assert 'revision: str = "0032"' in source
    assert 'down_revision: str | Sequence[str] | None = "0031"' in source
    assert "review_employees" in source
    assert "review_groups" in source
    assert "review_group_members" in source
    assert "documentControl.manageGroups" in source
    assert "documentControl.manageRoster" in source
    assert "INSERT INTO" in source.upper()
    codes = [code for code, *_ in SEED_REVIEW_GROUPS]
    assert len(codes) == 12
    assert codes == [
        "A_FINISHING",
        "A_REACTION",
        "A_SUPERVISOR",
        "B_FINISHING",
        "B_REACTION",
        "B_SUPERVISOR",
        "C_FINISHING",
        "C_REACTION",
        "C_SUPERVISOR",
        "D_FINISHING",
        "D_REACTION",
        "D_SUPERVISOR",
    ]
    for code, name, *_ in SEED_REVIEW_GROUPS:
        assert f'"{code}"' in source or f"'{code}'" in source
        assert f'"{name}"' in source or f"'{name}'" in source
    assert "A_FINISHING" in source and "D_SUPERVISOR" in source


def test_roster_mutations_require_narrow_permissions() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW, P.DOCUMENT_CONTROL_ADMIN
    )
    with TestClient(app) as client:
        assert client.get("/api/v1/documents/review-employees").status_code == 403
        assert client.get("/api/v1/documents/review-groups").status_code == 403
        assert (
            client.post(
                "/api/v1/documents/review-employees",
                json={"fullName": "X", "sourceSystem": "MANUAL"},
                headers=HEADERS,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/documents/review-groups",
                json={
                    "code": "Z_TEST",
                    "name": "Z Test",
                    "shift": "A",
                    "function": "FINISHING",
                },
                headers=HEADERS,
            ).status_code
            == 403
        )
    app.dependency_overrides.clear()


def test_quality_safety_paths_unaffected_by_roster_routes() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/quality/cost/records").status_code == 401
        assert client.get("/api/v1/safety/records").status_code in {401, 404, 405}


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
def test_seeded_groups_present(db_session: Session) -> None:
    groups = list_groups(db_session, active="all")
    codes = {row.code for row in groups.groups}
    assert {code for code, *_ in SEED_REVIEW_GROUPS} <= codes
    assert len([row for row in groups.groups if row.active]) >= 12


@requires_postgres
def test_employee_and_group_lifecycle_with_membership_and_audit(db_session: Session) -> None:
    actor = Actor("00000000-0000-4000-8000-000000000085", dt.datetime.now(dt.UTC))

    employee = create_employee(
        db_session,
        ReviewEmployeeCreate(
            full_name="  Alex Operator ",
            employee_number="E-100",
            employment_organization="LCY",
            source_system="manual",
            external_source_id="manual-alex",
            shift="a",
            functional_area="Finishing",
        ),
        actor,
    )
    db_session.commit()
    assert employee.full_name == "Alex Operator"
    assert employee.source_system == "MANUAL"
    assert employee.shift == "A"
    assert employee.active is True

    with pytest.raises(RosterRuleError) as duplicate:
        create_employee(
            db_session,
            ReviewEmployeeCreate(
                full_name="Alex Duplicate",
                source_system="MANUAL",
                external_source_id="manual-alex",
            ),
            actor,
        )
    assert duplicate.value.error == "external_source_duplicate"
    db_session.rollback()

    updated = update_employee(
        db_session,
        employee.id,
        ReviewEmployeeUpdate(
            full_name="Alex Ops",
            employee_number="E-100",
            employment_organization="LCY",
            external_source_id="manual-alex",
            shift="B",
            functional_area="Reaction",
        ),
        actor,
    )
    db_session.commit()
    assert updated.full_name == "Alex Ops"
    assert updated.shift == "B"

    inactive = deactivate_employee(db_session, employee.id, actor)
    db_session.commit()
    assert inactive.active is False
    active_only = list_employees(db_session, active="active")
    assert all(row.id != employee.id for row in active_only.employees)
    all_rows = list_employees(db_session, active="all", q="alex")
    assert any(row.id == employee.id and not row.active for row in all_rows.employees)

    active_again = reactivate_employee(db_session, employee.id, actor)
    db_session.commit()
    assert active_again.active is True

    group = create_group(
        db_session,
        ReviewGroupCreate(
            code="z_test_finish",
            name="Z Test Finishing",
            shift="A",
            function="FINISHING",
            description=" Temporary ",
            display_order=900,
        ),
        actor,
    )
    db_session.commit()
    assert group.code == "Z_TEST_FINISH"
    assert group.description == "Temporary"

    with pytest.raises(RosterRuleError) as group_dup:
        create_group(
            db_session,
            ReviewGroupCreate(
                code="Z_TEST_FINISH",
                name="Dup",
                shift="A",
                function="FINISHING",
            ),
            actor,
        )
    assert group_dup.value.error == "code_duplicate"
    db_session.rollback()

    patched = update_group(
        db_session,
        group.id,
        ReviewGroupUpdate(
            name="Z Test Finishing Ops",
            shift="B",
            function="REACTION",
            description=None,
            display_order=901,
        ),
        actor,
    )
    db_session.commit()
    assert patched.name == "Z Test Finishing Ops"
    assert patched.shift == "B"
    assert patched.function == "REACTION"

    member = add_group_member(
        db_session,
        group.id,
        ReviewGroupMemberAdd(employee_id=employee.id),
        actor,
    )
    db_session.commit()
    assert member.active is True
    assert member.full_name == "Alex Ops"

    with pytest.raises(RosterRuleError) as membership_dup:
        add_group_member(
            db_session,
            group.id,
            ReviewGroupMemberAdd(employee_id=employee.id),
            actor,
        )
    assert membership_dup.value.error == "membership_duplicate"
    db_session.rollback()

    detail = get_group(db_session, group.id)
    assert detail.member_count == 1
    assert detail.members[0].employee_id == employee.id

    removed = remove_group_member(db_session, group.id, member.id, actor)
    db_session.commit()
    assert removed.active is False
    assert removed.left_at is not None
    still_employee = list_employees(db_session, active="all", q="Alex Ops")
    assert any(row.id == employee.id and row.active for row in still_employee.employees)

    rejoined = add_group_member(
        db_session,
        group.id,
        ReviewGroupMemberAdd(employee_id=employee.id),
        actor,
    )
    db_session.commit()
    assert rejoined.id == member.id
    assert rejoined.active is True
    assert rejoined.left_at is None

    deactivate_employee(db_session, employee.id, actor)
    db_session.commit()
    history = get_group(db_session, group.id, include_inactive_members=False)
    assert history.member_count == 1
    assert history.members[0].employee_active is False

    off = deactivate_group(db_session, group.id, actor)
    db_session.commit()
    assert off.active is False
    on = reactivate_group(db_session, group.id, actor)
    db_session.commit()
    assert on.active is True

    with pytest.raises(EmployeeNotFoundError):
        update_employee(
            db_session,
            9_999_999,
            ReviewEmployeeUpdate(first_name="Nope", last_name="Person"),
            actor,
        )
    db_session.rollback()

    events = list(
        db_session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.entity_type.in_(
                    [
                        "documents.review_employee",
                        "documents.review_group",
                        "documents.review_group_member",
                    ]
                )
            )
            .order_by(AuditEvent.id)
        )
    )
    assert any(event.action == "create" for event in events)
    assert any(event.entity_type == "documents.review_employee" for event in events)
    assert any(event.entity_type == "documents.review_group" for event in events)
    assert any(event.entity_type == "documents.review_group_member" for event in events)


@requires_postgres
def test_roster_and_group_http_permissions(app: FastAPI) -> None:
    employee_id: int | None = None
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_MANAGE_ROSTER)
    with TestClient(app) as client:
        listed = client.get("/api/v1/documents/review-employees?active=all")
        assert listed.status_code == 200
        created = client.post(
            "/api/v1/documents/review-employees",
            json={
                "fullName": "HTTP Operator",
                "sourceSystem": "MANUAL",
                "employeeNumber": "H-1",
                "shift": "C",
            },
            headers=HEADERS,
        )
        assert created.status_code == 201, created.text
        employee_id = created.json()["id"]
        assert created.json()["fullName"] == "HTTP Operator"

        patched = client.patch(
            f"/api/v1/documents/review-employees/{employee_id}",
            json={
                "fullName": "HTTP Operator Updated",
                "employeeNumber": "H-1",
                "shift": "D",
            },
            headers=HEADERS,
        )
        assert patched.status_code == 200
        assert patched.json()["shift"] == "D"

        off = client.post(
            f"/api/v1/documents/review-employees/{employee_id}/deactivate",
            headers=HEADERS,
        )
        assert off.status_code == 200 and off.json()["active"] is False
        on = client.post(
            f"/api/v1/documents/review-employees/{employee_id}/reactivate",
            headers=HEADERS,
        )
        assert on.status_code == 200 and on.json()["active"] is True

        assert client.get("/api/v1/documents/review-groups").status_code == 403

    assert employee_id is not None
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_MANAGE_GROUPS)
    with TestClient(app) as client:
        groups = client.get("/api/v1/documents/review-groups?active=all")
        assert groups.status_code == 200
        codes = {row["code"] for row in groups.json()["groups"]}
        assert "A_FINISHING" in codes

        reference = client.get("/api/v1/documents/review-employees/reference")
        assert reference.status_code == 200
        assert any(row["id"] == employee_id for row in reference.json()["employees"])

        created_group = client.post(
            "/api/v1/documents/review-groups",
            json={
                "code": "HTTP_TEST_G",
                "name": "HTTP Test Group",
                "shift": "A",
                "function": "SUPERVISOR",
                "displayOrder": 950,
            },
            headers=HEADERS,
        )
        assert created_group.status_code == 201, created_group.text
        group_id = created_group.json()["id"]

        member = client.post(
            f"/api/v1/documents/review-groups/{group_id}/members",
            json={"employeeId": employee_id},
            headers=HEADERS,
        )
        assert member.status_code == 201, member.text
        member_id = member.json()["id"]

        detail = client.get(f"/api/v1/documents/review-groups/{group_id}")
        assert detail.status_code == 200
        assert detail.json()["memberCount"] == 1

        removed = client.post(
            f"/api/v1/documents/review-groups/{group_id}/members/{member_id}/remove",
            headers=HEADERS,
        )
        assert removed.status_code == 200
        assert removed.json()["active"] is False

        assert client.get("/api/v1/documents/review-employees").status_code == 403

    app.dependency_overrides.clear()
