"""DOCCTRL-086: review group assignments and frozen employee statuses."""

from __future__ import annotations

import datetime as dt
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Connection, Engine, insert, select
from sqlalchemy.orm import Session, sessionmaker

from app.audit.models import AuditEvent
from app.auth.models import User, UserRole
from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.models import Department, ReviewGroup, ReviewGroupMember
from app.documents.register_service import create_controlled_document
from app.documents.review_service import create_review
from app.documents.roster_service import create_employee
from app.documents.schemas import (
    ControlledDocumentCreate,
    DocumentReviewCreate,
    ReviewEmployeeCreate,
)
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION_0033 = next(VERSIONS.glob("*-0033_document_control_review_assignments.py"))
REVIEWER = "00000000-0000-4000-8000-000000000086"


def test_assignment_migration_is_additive() -> None:
    source = MIGRATION_0033.read_text(encoding="utf-8")
    assert 'revision: str = "0033"' in source
    assert 'down_revision: str | Sequence[str] | None = "0032"' in source
    assert "review_group_assignments" in source
    assert "review_employee_assignments" in source
    assert "pending" in source and "completed" in source and "excused" in source


def test_assignment_mutations_require_manage_reviews() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/documents/reviews/1/assignment-groups",
                json={"version": 1, "groupIds": [1]},
                headers=HEADERS,
            ).status_code
            == 403
        )
    app.dependency_overrides.clear()


def test_quality_safety_isolation_unchanged() -> None:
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


def _ensure_user(db: Session, user_id: str, email: str, *, roles: tuple[str, ...]) -> None:
    user_uuid = uuid.UUID(user_id)
    now = dt.datetime.now(dt.UTC)
    if db.get(User, user_uuid) is None:
        db.add(
            User(
                id=user_uuid,
                email=email.lower(),
                name="Assignment Reviewer",
                status="active",
                password_hash=None,
                created_at=now,
                created_by="test",
                updated_at=now,
                updated_by="test",
            )
        )
        db.flush()
    for role in roles:
        already = db.scalar(
            select(UserRole.user_id).where(
                UserRole.user_id == user_uuid, UserRole.role_code == role
            )
        )
        if already is None:
            db.execute(
                insert(UserRole).values(user_id=user_uuid, role_code=role, assigned_by="test")
            )
    db.flush()


@requires_postgres
def test_assign_groups_expand_status_and_history(db_session: Session, app: FastAPI) -> None:
    actor = Actor("00000000-0000-4000-8000-000000000001", dt.datetime.now(dt.UTC))
    qual = db_session.scalar(select(Department).where(Department.code == "QUAL"))
    assert qual is not None
    _ensure_user(
        db_session,
        REVIEWER,
        "assign-reviewer@example.com",
        roles=("DOCUMENT_CONTROL_USER",),
    )

    group = db_session.scalar(select(ReviewGroup).where(ReviewGroup.code == "A_FINISHING"))
    assert group is not None

    employee = create_employee(
        db_session,
        ReviewEmployeeCreate(
            full_name="Assignment Tester",
            employee_number="A-086",
            source_system="MANUAL",
            external_source_id="manual-086-assign",
            shift="A",
            functional_area="Finishing",
        ),
        actor,
    )
    db_session.flush()
    db_session.add(
        ReviewGroupMember(
            group_id=group.id,
            employee_id=employee.id,
            active=True,
            joined_at=actor.now,
            left_at=None,
            created_at=actor.now,
            created_by=actor.actor_id,
            updated_at=actor.now,
            updated_by=actor.actor_id,
        )
    )
    doc = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"ASN-{uuid.uuid4().hex[:8]}",
            title="Assignment Target",
            department_id=qual.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            due_next=dt.date(2026, 6, 1),
            document_owner="Owner",
            sharepoint_url="https://contoso.sharepoint.com/sites/docs/asn",
        ),
        actor,
    )
    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        actor,
    )
    db_session.commit()

    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW,
        P.DOCUMENT_CONTROL_MANAGE_REVIEWS,
        P.DOCUMENT_CONTROL_REVIEW,
        user_id=uuid.UUID(REVIEWER),
    )
    with TestClient(app) as client:
        assigned = client.post(
            f"/api/v1/documents/reviews/{review.id}/assignment-groups",
            json={"version": review.version, "groupIds": [group.id]},
            headers=HEADERS,
        )
        assert assigned.status_code == 200, assigned.text
        body = assigned.json()
        assert any(row["groupId"] == group.id and row["active"] for row in body["groupAssignments"])
        employee_row = next(
            row for row in body["employeeAssignments"] if row["employeeId"] == employee.id
        )
        assert employee_row["status"] == "pending"
        assert employee_row["fullName"] == "Assignment Tester"
        version = body["version"]

        completed = client.patch(
            f"/api/v1/documents/reviews/{review.id}/employee-assignments/{employee_row['id']}",
            json={"version": version, "status": "completed"},
            headers=HEADERS,
        )
        assert completed.status_code == 200, completed.text
        assert completed.json()["assignmentSummary"]["completed"] == 1
        version = completed.json()["version"]

        excused = client.patch(
            f"/api/v1/documents/reviews/{review.id}/employee-assignments/{employee_row['id']}",
            json={"version": version, "status": "excused", "excusedReason": "Training"},
            headers=HEADERS,
        )
        assert excused.status_code == 200, excused.text
        updated = next(
            row for row in excused.json()["employeeAssignments"] if row["id"] == employee_row["id"]
        )
        assert updated["status"] == "excused"
        assert updated["excusedReason"] == "Training"
        version = excused.json()["version"]

        group_assignment_id = next(
            row["id"]
            for row in excused.json()["groupAssignments"]
            if row["groupId"] == group.id and row["active"]
        )
        removed = client.post(
            f"/api/v1/documents/reviews/{review.id}/assignment-groups/{group_assignment_id}/remove",
            json={"version": version},
            headers=HEADERS,
        )
        assert removed.status_code == 200, removed.text
        assert any(
            row["id"] == group_assignment_id and not row["active"]
            for row in removed.json()["groupAssignments"]
        )
        assert any(row["id"] == employee_row["id"] for row in removed.json()["employeeAssignments"])

        membership = db_session.scalar(
            select(ReviewGroupMember).where(
                ReviewGroupMember.group_id == group.id,
                ReviewGroupMember.employee_id == employee.id,
            )
        )
        assert membership is not None
        membership.active = False
        membership.left_at = actor.now
        db_session.commit()

        detail = client.get(f"/api/v1/documents/reviews/{review.id}")
        assert detail.status_code == 200
        assert any(row["id"] == employee_row["id"] for row in detail.json()["employeeAssignments"])

    events = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.entity_type.in_(
                    [
                        "documents.review_group_assignment",
                        "documents.review_employee_assignment",
                    ]
                )
            )
        )
    )
    assert any(event.action == "create" for event in events)
    app.dependency_overrides.clear()
