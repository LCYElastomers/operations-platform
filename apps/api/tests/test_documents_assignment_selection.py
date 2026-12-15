"""Roster/group selection for SOP review assignments (shift/function filters)."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Engine, insert, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.auth.models import User, UserRole
from app.core.authorization import get_user_principal
from app.core.permissions import Permission
from app.documents.assignment_selection import preview_selection, resolve_selection
from app.documents.models import Department, ReviewEmployeeAssignment, ReviewGroup
from app.documents.register_service import create_controlled_document
from app.documents.review_service import create_review
from app.documents.roster_service import add_group_member, create_employee, deactivate_employee
from app.documents.schemas import (
    AssignmentSelectionIn,
    ControlledDocumentCreate,
    DocumentReviewCreate,
    ReviewEmployeeCreate,
    ReviewGroupMemberAdd,
    ShiftFunctionPairIn,
)
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
REVIEWER = "00000000-0000-4000-8000-000000000286"
MANAGER = "00000000-0000-4000-8000-000000000287"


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
    return Actor(actor_id=MANAGER, now=dt.datetime.now(dt.UTC))


def _ensure_reviewer(db: Session) -> None:
    user_uuid = uuid.UUID(REVIEWER)
    now = dt.datetime.now(dt.UTC)
    if db.get(User, user_uuid) is None:
        db.add(
            User(
                id=user_uuid,
                email=f"sel-reviewer-{user_uuid.hex[:8]}@example.com",
                name="Pat Coordinator",
                status="active",
                password_hash=None,
                created_at=now,
                created_by="test",
                updated_at=now,
                updated_by="test",
            )
        )
        db.flush()
    already = db.scalar(
        select(UserRole.user_id).where(
            UserRole.user_id == user_uuid, UserRole.role_code == "DOCUMENT_CONTROL_USER"
        )
    )
    if already is None:
        db.execute(
            insert(UserRole).values(
                user_id=user_uuid, role_code="DOCUMENT_CONTROL_USER", assigned_by="test"
            )
        )
        db.flush()


def _seed_roster(db: Session) -> dict[str, int]:
    actor = _actor()
    a_finish = create_employee(
        db,
        ReviewEmployeeCreate(
            full_name="Ada Finishing A",
            employee_number="E-A-F",
            source_system="MANUAL",
            shift="A",
            functional_area="Finishing",
            email="ada@example.test",
        ),
        actor,
    )
    a_react = create_employee(
        db,
        ReviewEmployeeCreate(
            full_name="Ray Reaction A",
            employee_number="E-A-R",
            source_system="MANUAL",
            shift="A",
            functional_area="Reaction",
            email=None,
        ),
        actor,
    )
    b_finish = create_employee(
        db,
        ReviewEmployeeCreate(
            full_name="Bea Finishing B",
            employee_number="E-B-F",
            source_system="MANUAL",
            shift="B",
            functional_area="FINISHING",
            email="bea@example.test",
        ),
        actor,
    )
    inactive = create_employee(
        db,
        ReviewEmployeeCreate(
            full_name="Idle Inactive",
            employee_number="E-X",
            source_system="MANUAL",
            shift="A",
            functional_area="Finishing",
            email="idle@example.test",
        ),
        actor,
    )
    deactivate_employee(db, inactive.id, actor)

    group = db.scalar(select(ReviewGroup).where(ReviewGroup.code == "A_FINISHING"))
    assert group is not None
    add_group_member(db, group.id, ReviewGroupMemberAdd(employee_id=a_finish.id), actor)

    return {
        "a_finish": a_finish.id,
        "a_react": a_react.id,
        "b_finish": b_finish.id,
        "inactive": inactive.id,
        "group_a_finishing": group.id,
    }


@requires_postgres
def test_preview_shift_function_union_and_dedupe(db_session: Session) -> None:
    ids = _seed_roster(db_session)
    preview = preview_selection(
        db_session,
        AssignmentSelectionIn(shifts=["A"], functions=["FINISHING"]),
    )
    resolved_ids = {row.id for row in preview.employees}
    assert ids["a_finish"] in resolved_ids
    assert ids["a_react"] in resolved_ids
    assert ids["b_finish"] in resolved_ids
    assert ids["inactive"] not in resolved_ids
    assert preview.unique_employee_count == 3
    assert preview.with_email_count == 2
    assert preview.without_email_count == 1


@requires_postgres
def test_preview_shift_function_pair_intersection(db_session: Session) -> None:
    ids = _seed_roster(db_session)
    preview = preview_selection(
        db_session,
        AssignmentSelectionIn(
            shift_function_pairs=[ShiftFunctionPairIn(shift="A", function="FINISHING")]
        ),
    )
    resolved_ids = {row.id for row in preview.employees}
    assert resolved_ids == {ids["a_finish"]}


@requires_postgres
def test_inactive_employee_rejected_for_explicit_pick(db_session: Session) -> None:
    ids = _seed_roster(db_session)
    with pytest.raises(Exception) as raised:
        resolve_selection(
            db_session,
            AssignmentSelectionIn(employee_ids=[ids["inactive"]]),
        )
    assert getattr(raised.value, "error", "") == "employee_inactive"


@requires_postgres
def test_create_review_with_shift_filter_snapshots(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = _seed_roster(db_session)
    _ensure_reviewer(db_session)
    prod = db_session.scalar(select(Department).where(Department.code == "PROD"))
    assert prod is not None
    actor = _actor()
    document = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"SOP-SEL-{uuid.uuid4().hex[:8].upper()}",
            title="Selection SOP",
            document_type="sop",
            department_id=prod.id,
            revision="A",
            review_frequency_days=365,
            due_next=dt.date(2027, 1, 1),
            document_owner="Pat",
            sharepoint_url="https://contoso.sharepoint.com/sites/sop/doc.docx",
        ),
        actor,
    )
    monkeypatch.setattr(
        "app.documents.assignment_notifications.sharepoint_url_is_https",
        lambda _url: True,
    )
    review = create_review(
        db_session,
        document.id,
        DocumentReviewCreate(
            assigned_reviewer_user_id=REVIEWER,
            due_date=dt.date.today() + dt.timedelta(days=14),
            shifts=["A"],
            employee_ids=[ids["b_finish"]],
            notify=True,
        ),
        actor,
    )
    assignments = list(
        db_session.scalars(
            select(ReviewEmployeeAssignment).where(
                ReviewEmployeeAssignment.review_id == review.id
            )
        )
    )
    assigned_employee_ids = {row.employee_id for row in assignments}
    assert ids["a_finish"] in assigned_employee_ids
    assert ids["a_react"] in assigned_employee_ids
    assert ids["b_finish"] in assigned_employee_ids
    assert ids["inactive"] not in assigned_employee_ids
    assert {row.full_name for row in assignments} >= {
        "Ada Finishing A",
        "Ray Reaction A",
        "Bea Finishing B",
    }


@requires_postgres
def test_preview_endpoint_requires_manage_reviews() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/documents/review-assignment-preview",
            json={"shifts": ["A"]},
            headers=HEADERS,
        )
        assert response.status_code == 403
    app.dependency_overrides.clear()


@requires_postgres
def test_quality_safety_isolation_unchanged_for_selection() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/quality/cost/records").status_code == 401
        assert client.get("/api/v1/safety/observations").status_code in {401, 404}


def test_selection_module_source_guards() -> None:
    source = Path("app/documents/assignment_selection.py").read_text(encoding="utf-8")
    assert "resolve_selection" in source
    assert "REVIEW_SHIFTS" in source
    assert "REVIEW_GROUP_FUNCTIONS" in source
    rounds = Path("app/documents/review_round_service.py").read_text(encoding="utf-8")
    assert "confirm_review_assignments" in rounds
