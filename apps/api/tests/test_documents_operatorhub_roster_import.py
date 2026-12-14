"""DOCCTRL-090C: OperatorHub → Document Control employee roster import."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Connection, Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.authorization import get_user_principal
from app.core.permissions import Permission
from app.documents import operatorhub_roster_import, roster_service
from app.documents.models import ReviewEmployee, ReviewGroup, ReviewGroupMember
from app.documents.operatorhub_source import (
    OperatorHubEmployeeRow,
    employee_is_active_in_source,
    employee_source_id_for_uuid,
    map_employee_function,
    map_employee_shift,
    proposed_review_group_code,
)
from app.documents.schemas import (
    OperatorHubRosterRowResolution,
    ReviewEmployeeCreate,
    ReviewGroupMemberAdd,
)
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
ACTOR_ID = "00000000-0000-4000-8000-00000000009c"
PROVISION = (
    Path(__file__).resolve().parents[3]
    / "scripts"
    / "sql"
    / "provision_operatorhub_readonly.sql"
)


def _employee(
    *,
    employee_id: str | None = None,
    number: str = "1001",
    first: str = "Pat",
    last: str = "Operator",
    shift: str | None = "A",
    team: str | None = None,
    production_area: str | None = "REACTION",
    employee_type: str | None = "OPERATOR",
    employment_status: str | None = "ACTIVE",
    job_title: str | None = None,
    is_active: bool = True,
    is_archived: bool = False,
) -> OperatorHubEmployeeRow:
    return OperatorHubEmployeeRow(
        id=employee_id or str(uuid.uuid4()),
        employee_number=number,
        first_name=first,
        last_name=last,
        display_name=None,
        preferred_name=None,
        shift=shift,
        team=team,
        production_area=production_area,
        employee_type=employee_type,
        employment_status=employment_status,
        job_title=job_title,
        title_description=None,
        department=None,
        is_active=is_active,
        is_archived=is_archived,
    )


def test_provision_sql_documents_employee_select_grant() -> None:
    source = PROVISION.read_text(encoding="utf-8")
    assert 'GRANT SELECT ON TABLE "Employee"' in source
    assert "DOCCTRL-090C" in source
    assert "Do not auto-apply" in source or "does not expand" in source.casefold()


def test_map_shift_and_function_and_group_proposal() -> None:
    row = _employee(shift="Shift B", production_area="Finishing", employee_type="OPERATOR")
    assert map_employee_shift(row) == "B"
    assert map_employee_function(row) == "FINISHING"
    assert proposed_review_group_code("B", "FINISHING") == "B_FINISHING"

    supervisor = _employee(
        shift="C",
        production_area=None,
        employee_type="SUPERVISOR",
    )
    assert map_employee_function(supervisor) == "SUPERVISOR"
    assert proposed_review_group_code("C", "SUPERVISOR") == "C_SUPERVISOR"

    incomplete = _employee(shift=None, team=None, production_area=None, employee_type=None)
    assert map_employee_shift(incomplete) is None
    assert map_employee_function(incomplete) is None
    assert proposed_review_group_code(None, "REACTION") is None


def test_inactive_source_detection() -> None:
    assert employee_is_active_in_source(_employee(is_active=True, is_archived=False)) is True
    assert employee_is_active_in_source(_employee(is_active=False)) is False
    assert employee_is_active_in_source(_employee(is_archived=True)) is False
    assert (
        employee_is_active_in_source(_employee(employment_status="TERMINATED")) is False
    )


def test_roster_import_requires_manage_roster_and_groups() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_MANAGE_ROSTER
    )
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/documents/imports/operatorhub-roster/preview",
                json={},
                headers=HEADERS,
            ).status_code
            == 403
        )
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_MANAGE_ROSTER,
        P.DOCUMENT_CONTROL_MANAGE_GROUPS,
    )
    with TestClient(app) as client:
        # Destination/source may fail later; permission gate must admit the call.
        response = client.post(
            "/api/v1/documents/imports/operatorhub-roster/preview",
            json={},
            headers=HEADERS,
        )
        assert response.status_code != 403
    app.dependency_overrides.clear()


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
    return Actor(ACTOR_ID, dt.datetime.now(dt.UTC))


@requires_postgres
def test_preview_maps_identity_groups_inactive_and_duplicates(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    oh_id = str(uuid.uuid4())
    duplicate_number = f"OH-{uuid.uuid4().hex[:6]}"
    rows = [
        _employee(
            employee_id=oh_id,
            number=duplicate_number,
            shift="A",
            production_area="REACTION",
        ),
        _employee(
            number=duplicate_number,
            first="Dup",
            last="Row",
            shift="B",
            production_area="FINISHING",
        ),
        _employee(
            number=f"INACT-{uuid.uuid4().hex[:5]}",
            shift="D",
            production_area="FINISHING",
            is_active=False,
        ),
        _employee(
            number=f"MISS-{uuid.uuid4().hex[:5]}",
            shift=None,
            production_area=None,
            employee_type=None,
        ),
    ]
    monkeypatch.setattr(
        operatorhub_roster_import, "extract_employees", lambda url=None: rows
    )

    preview = operatorhub_roster_import.preview_roster(db_session)
    assert preview.extracted_count == 4
    assert preview.source_worksheet == "Employee"
    assert preview.destination_database  # destination guard ran

    primary = next(row for row in preview.rows if row.operatorhub_employee_uuid == oh_id)
    assert primary.source_id == employee_source_id_for_uuid(oh_id)
    assert primary.disposition == "duplicate_in_extract"
    assert primary.proposed_group_code == "A_REACTION"
    assert "duplicate_employee_number_in_extract" in primary.exception_types
    assert primary.import_ready is False

    inactive = next(
        row for row in preview.rows if "inactive_source_employee" in row.exception_types
    )
    assert inactive.active is False
    assert inactive.proposed_group_code == "D_FINISHING"

    incomplete = next(
        row
        for row in preview.rows
        if "missing_shift" in row.exception_types and "missing_function" in row.exception_types
    )
    assert incomplete.proposed_group_code is None
    # Incomplete mapping does not block employee create when identity is present.
    assert incomplete.import_ready is True


@requires_postgres
def test_preserve_manual_and_prevent_duplicate_imports(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    actor = _actor()
    number = f"MAN-{uuid.uuid4().hex[:6]}"
    manual = roster_service.create_employee(
        db_session,
        ReviewEmployeeCreate(
            full_name="Manual Person",
            employee_number=number,
            source_system="MANUAL",
            shift="A",
            functional_area="Finishing",
        ),
        actor,
    )
    db_session.flush()

    oh_id = str(uuid.uuid4())
    monkeypatch.setattr(
        operatorhub_roster_import,
        "extract_employees",
        lambda url=None: [
            _employee(
                employee_id=oh_id,
                number=number,
                shift="A",
                production_area="FINISHING",
            )
        ],
    )
    preview = operatorhub_roster_import.preview_roster(db_session)
    row = preview.rows[0]
    assert row.disposition == "preserve_manual"
    assert row.matched_employee_id == manual.id
    assert row.import_ready is False
    assert "preserve_manual_record" in row.exception_types


@requires_postgres
def test_import_create_update_group_assignment_and_repeat(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    actor = _actor()
    oh_id = str(uuid.uuid4())
    number = f"IMP-{uuid.uuid4().hex[:6]}"
    source_rows = [
        _employee(
            employee_id=oh_id,
            number=number,
            first="Casey",
            last="Reaction",
            shift="A",
            production_area="REACTION",
        )
    ]
    monkeypatch.setattr(
        operatorhub_roster_import, "extract_employees", lambda url=None: source_rows
    )

    preview = operatorhub_roster_import.preview_roster(db_session)
    row = preview.rows[0]
    assert row.disposition == "new_employee"
    assert row.import_ready is True
    assert row.proposed_group_code == "A_REACTION"
    source_id = row.source_id

    approval = operatorhub_roster_import.create_approval(
        db_session,
        approved_source_ids=[source_id],
        actor=actor,
    )
    first = operatorhub_roster_import.execute_import(
        db_session,
        approval.approval_id,
        confirm=True,
        approved_source_ids=[source_id],
        actor=actor,
    )
    assert first.status == "applied"
    assert first.created_count == 1
    employee_pk = first.rows[0].document_id
    assert employee_pk is not None

    employee = db_session.get(ReviewEmployee, employee_pk)
    assert employee is not None
    assert employee.source_system == "OPERATORHUB"
    assert employee.external_source_id == source_id
    assert employee.employee_number == number
    assert employee.shift == "A"
    assert employee.functional_area == "Reaction"

    memberships = list(
        db_session.scalars(
            select(ReviewGroupMember).where(
                ReviewGroupMember.employee_id == employee_pk,
                ReviewGroupMember.active.is_(True),
            )
        )
    )
    assert len(memberships) == 1
    group = db_session.get(ReviewGroup, memberships[0].group_id)
    assert group is not None
    assert group.code == "A_REACTION"

    # Repeat import updates existing OH row; does not create a duplicate.
    source_rows[0] = _employee(
        employee_id=oh_id,
        number=number,
        first="Casey",
        last="Updated",
        shift="A",
        production_area="REACTION",
    )
    preview2 = operatorhub_roster_import.preview_roster(db_session)
    assert preview2.rows[0].disposition == "potential_update"
    assert preview2.rows[0].matched_employee_id == employee_pk

    approval2 = operatorhub_roster_import.create_approval(
        db_session,
        approved_source_ids=[source_id],
        actor=actor,
    )
    second = operatorhub_roster_import.execute_import(
        db_session,
        approval2.approval_id,
        confirm=True,
        approved_source_ids=[source_id],
        actor=actor,
    )
    assert second.status == "applied"
    assert second.created_count == 0
    assert second.updated_count == 1

    reloaded = db_session.get(ReviewEmployee, employee_pk)
    assert reloaded is not None
    assert reloaded.full_name == "Casey Updated"
    assert reloaded.external_source_id == source_id

    oh_count = db_session.scalars(
        select(ReviewEmployee).where(
            ReviewEmployee.source_system == "OPERATORHUB",
            ReviewEmployee.employee_number == number,
        )
    ).all()
    assert len(list(oh_count)) == 1


@requires_postgres
def test_group_change_requires_confirmation(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    actor = _actor()
    oh_id = str(uuid.uuid4())
    number = f"GRP-{uuid.uuid4().hex[:6]}"
    source_id = employee_source_id_for_uuid(oh_id)

    created = roster_service.create_employee(
        db_session,
        ReviewEmployeeCreate(
            full_name="Group Change",
            employee_number=number,
            source_system="OPERATORHUB",
            external_source_id=source_id,
            shift="A",
            functional_area="Finishing",
        ),
        actor,
    )
    finishing = db_session.scalar(
        select(ReviewGroup).where(ReviewGroup.code == "A_FINISHING")
    )
    assert finishing is not None
    roster_service.add_group_member(
        db_session,
        finishing.id,
        ReviewGroupMemberAdd(employee_id=created.id),
        actor,
    )
    db_session.flush()

    monkeypatch.setattr(
        operatorhub_roster_import,
        "extract_employees",
        lambda url=None: [
            _employee(
                employee_id=oh_id,
                number=number,
                shift="A",
                production_area="REACTION",
            )
        ],
    )
    preview = operatorhub_roster_import.preview_roster(db_session)
    row = preview.rows[0]
    assert row.disposition == "potential_update"
    assert row.proposed_group_code == "A_REACTION"
    assert "group_change_requires_review" in row.exception_types
    assert row.import_ready is False

    preview2 = operatorhub_roster_import.preview_roster(
        db_session,
        resolutions={
            source_id: OperatorHubRosterRowResolution(confirm_group_change=True),
        },
    )
    assert preview2.rows[0].import_ready is True


@requires_postgres
def test_execute_requires_confirm(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    stable = [
        _employee(
            employee_id=str(uuid.uuid4()),
            number=f"CF-{uuid.uuid4().hex[:5]}",
            shift="B",
            production_area="FINISHING",
        )
    ]
    monkeypatch.setattr(
        operatorhub_roster_import,
        "extract_employees",
        lambda url=None: stable,
    )
    preview = operatorhub_roster_import.preview_roster(db_session)
    source_id = preview.rows[0].source_id
    approval = operatorhub_roster_import.create_approval(
        db_session,
        approved_source_ids=[source_id],
        actor=_actor(),
    )
    with pytest.raises(operatorhub_roster_import.OperatorHubRosterImportError) as err:
        operatorhub_roster_import.execute_import(
            db_session,
            approval.approval_id,
            confirm=False,
            approved_source_ids=[source_id],
            actor=_actor(),
        )
    assert err.value.error == "confirmation_required"
