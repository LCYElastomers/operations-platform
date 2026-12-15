"""DOCCTRL roster email + SOP assignment notification safeguards."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from postgres_support import requires_postgres
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.engine import Connection

from app.documents.assignment_notifications import (
    EVENT_SOP_ASSIGNMENT_NOTIFIED,
    AssignmentNotifyError,
    confirm_assignments_and_notify,
    resend_assignment_notification,
)
from app.documents.email_util import normalize_email
from app.documents.models import (
    Department,
    DocumentReviewRound,
    ReviewEmployeeAssignment,
)
from app.documents.register_service import create_controlled_document
from app.documents.review_service import create_review
from app.documents.roster_service import create_employee
from app.documents.schemas import (
    ControlledDocumentCreate,
    DocumentReviewCreate,
    ReviewEmployeeCreate,
)
from app.documents.service import Actor
from app.notifications.models import NotificationEvent, NotificationOutbox

VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION_0038 = next(VERSIONS.glob("*-0038_document_control_roster_email_notify.py"))


def test_normalize_email_valid_and_invalid() -> None:
    assert normalize_email("  Ada@Example.COM ") == "ada@example.com"
    assert normalize_email("") is None
    assert normalize_email(None) is None
    with pytest.raises(ValueError, match="email_invalid"):
        normalize_email("not-an-email")


def test_migration_0038_is_additive() -> None:
    source = MIGRATION_0038.read_text(encoding="utf-8")
    assert 'revision: str = "0038"' in source
    assert 'down_revision: str | Sequence[str] | None = "0037"' in source
    assert "email" in source
    assert "email_origin" in source
    assert "document_control.sop_assignment.notified" in source
    assert '"enabled": False' in source or "enabled\": False" in source or "enabled': False" in source


def test_quality_safety_isolation_unchanged_for_assignment_notify() -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as client:
        assert client.get("/api/v1/quality/cost/records").status_code == 401
        assert client.get("/api/v1/safety/observations").status_code in {401, 404}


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


REVIEWER_ID = "00000000-0000-4000-8000-000000000199"


def _actor() -> Actor:
    return Actor(actor_id="00000000-0000-4000-8000-000000000099", now=dt.datetime.now(dt.UTC))


def _ensure_reviewer(db: Session) -> None:
    from sqlalchemy import insert

    from app.auth.models import User, UserRole

    user_uuid = uuid.UUID(REVIEWER_ID)
    now = dt.datetime.now(dt.UTC)
    if db.get(User, user_uuid) is None:
        db.add(
            User(
                id=user_uuid,
                email=f"notify-reviewer-{user_uuid.hex[:8]}@example.com",
                name="Notify Reviewer",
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


def _seed(
    db: Session,
    *,
    sharepoint_url: str | None = "https://contoso.sharepoint.com/sites/sop/doc.docx",
    with_email: bool = True,
    inactive: bool = False,
    force_invalid_sharepoint_after_create: bool = False,
) -> tuple[int, int, int]:
    """Return review_id, round_id, assignment_id."""
    from app.documents.models import ControlledDocument
    from app.documents.roster_service import deactivate_employee

    _ensure_reviewer(db)
    prod = db.scalar(select(Department).where(Department.code == "PROD"))
    assert prod is not None
    actor = _actor()
    create_url = (
        "https://contoso.sharepoint.com/sites/sop/doc.docx"
        if force_invalid_sharepoint_after_create
        else sharepoint_url
    )
    document = create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=f"SOP-NOTIFY-{uuid.uuid4().hex[:8].upper()}",
            title="Notify test SOP",
            document_type="sop",
            department_id=prod.id,
            revision="A",
            review_frequency_days=365,
            due_next=dt.date(2027, 1, 1),
            document_owner="Pat",
            sharepoint_url=create_url,
        ),
        actor,
    )
    row = db.get(ControlledDocument, document.id)
    assert row is not None
    if force_invalid_sharepoint_after_create:
        row.sharepoint_url = sharepoint_url
        db.flush()

    emp = create_employee(
        db,
        ReviewEmployeeCreate(
            full_name="Ada Lovelace",
            employee_number=f"N{uuid.uuid4().hex[:6]}",
            source_system="MANUAL",
            shift="A",
            functional_area="Finishing",
            email="ada@example.com" if with_email else None,
        ),
        actor,
    )
    if inactive:
        emp = deactivate_employee(db, emp.id, actor)

    review = create_review(
        db,
        document.id,
        DocumentReviewCreate(
            assigned_reviewer_user_id=REVIEWER_ID,
            due_date=dt.date.today() + dt.timedelta(days=14),
            employee_ids=[emp.id],
            # Exercise confirm-notify separately; create still freezes assignments.
            notify=False,
        ),
        actor,
    )
    review_round = db.scalar(
        select(DocumentReviewRound)
        .where(DocumentReviewRound.review_id == review.id)
        .order_by(DocumentReviewRound.round_number.desc())
    )
    assert review_round is not None
    assignment = db.scalar(
        select(ReviewEmployeeAssignment).where(
            ReviewEmployeeAssignment.review_id == review.id,
            ReviewEmployeeAssignment.round_id == review_round.id,
            ReviewEmployeeAssignment.employee_id == emp.id,
        )
    )
    assert assignment is not None
    return review.id, review_round.id, assignment.id


@requires_postgres
def test_confirm_requires_explicit_flag(db_session: Session) -> None:
    review_id, round_id, _ = _seed(db_session)
    with pytest.raises(AssignmentNotifyError) as exc:
        confirm_assignments_and_notify(
            db_session,
            review_id=review_id,
            round_id=round_id,
            confirm=False,
            actor=_actor(),
        )
    assert exc.value.error == "confirmation_required"


@requires_postgres
def test_confirm_queues_and_skips_missing_email(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.documents.assignment_notifications.has_enabled_workflow",
        lambda *_a, **_k: False,
    )
    review_id, round_id, assignment_id = _seed(db_session, with_email=True)
    # Second employee without email on same round
    actor = _actor()
    emp2 = create_employee(
        db_session,
        ReviewEmployeeCreate(
            full_name="No Email",
            employee_number=f"N{uuid.uuid4().hex[:6]}",
            source_system="MANUAL",
            shift="B",
            functional_area="Reaction",
            email=None,
        ),
        actor,
    )
    from app.documents.models import ReviewEmployee

    emp_row = db_session.get(ReviewEmployee, emp2.id)
    assert emp_row is not None
    assignment2 = ReviewEmployeeAssignment(
        review_id=review_id,
        round_id=round_id,
        employee_id=emp_row.id,
        employee_public_id=emp_row.employee_id,
        employee_number=emp_row.employee_number,
        full_name=emp_row.full_name,
        source_system=emp_row.source_system,
        shift=emp_row.shift,
        functional_area=emp_row.functional_area,
        status="pending",
        status_changed_by=actor.actor_id,
        created_by=actor.actor_id,
        updated_by=actor.actor_id,
    )
    db_session.add(assignment2)
    db_session.flush()

    result = confirm_assignments_and_notify(
        db_session,
        review_id=review_id,
        round_id=round_id,
        confirm=True,
        actor=actor,
    )
    assert result.selected_count == 2
    assert result.queued_count == 1
    assert result.paper_distribution_count == 1
    assert result.workflow_enabled is False
    assert result.sharepoint_valid is True

    events = list(
        db_session.scalars(
            select(NotificationEvent).where(
                NotificationEvent.event_type_code == EVENT_SOP_ASSIGNMENT_NOTIFIED
            )
        )
    )
    assert len(events) == 1
    assert list(db_session.scalars(select(NotificationOutbox))) == []

    first = db_session.get(ReviewEmployeeAssignment, assignment_id)
    assert first is not None
    assert first.notification_status == "queued"


@requires_postgres
def test_invalid_sharepoint_and_duplicate_and_resend(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.documents.assignment_notifications.has_enabled_workflow",
        lambda *_a, **_k: False,
    )
    # DB check constraint rejects non-HTTPS SharePoint URLs; simulate invalid
    # link detection without violating storage rules.
    monkeypatch.setattr(
        "app.documents.assignment_notifications.sharepoint_url_is_https",
        lambda _url: False,
    )
    review_id, round_id, assignment_id = _seed(db_session)
    result = confirm_assignments_and_notify(
        db_session,
        review_id=review_id,
        round_id=round_id,
        confirm=True,
        actor=_actor(),
    )
    assert result.queued_count == 0
    assert result.sharepoint_valid is False
    assignment = db_session.get(ReviewEmployeeAssignment, assignment_id)
    assert assignment is not None
    assert assignment.notification_status == "skipped_invalid_link"

    monkeypatch.setattr(
        "app.documents.assignment_notifications.sharepoint_url_is_https",
        lambda url: bool(url and str(url).lower().startswith("https://")),
    )

    resent = resend_assignment_notification(
        db_session,
        review_id=review_id,
        assignment_id=assignment_id,
        actor=_actor(),
    )
    assert resent.outcome == "queued"
    db_session.refresh(assignment)
    assert assignment.notification_status == "queued"

    # Duplicate confirm does not queue again
    again = confirm_assignments_and_notify(
        db_session,
        review_id=review_id,
        round_id=round_id,
        confirm=True,
        actor=_actor(),
    )
    assert again.queued_count == 0
