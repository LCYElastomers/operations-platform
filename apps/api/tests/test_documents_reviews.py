"""DOCCTRL-040: review lifecycle service and API against PostgreSQL."""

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
from sqlalchemy import Connection, Engine, insert, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.audit.models import AuditEvent
from app.auth.models import User, UserRole
from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.models import Department
from app.documents.register_service import create_controlled_document
from app.documents.review_service import (
    ReviewConflictError,
    ReviewRuleError,
    add_action,
    create_review,
    get_review,
    list_eligible_reviewers,
    prepare_signoff,
    reassign,
    resolve_action,
    sign_off,
    start_review,
)
from app.documents.schemas import (
    ControlledDocumentCreate,
    DocumentReviewActionCreate,
    DocumentReviewActionResolve,
    DocumentReviewCreate,
    DocumentReviewReassign,
    DocumentReviewSignOff,
    DocumentReviewVersioned,
)
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
MIGRATION_0024 = next(
    (Path(__file__).parents[1] / "alembic" / "versions").glob(
        "*-0024_document_control_reviews.py"
    )
)
REVIEWER = "00000000-0000-4000-8000-000000000011"
APPROVER = "00000000-0000-4000-8000-000000000012"


def test_review_migration_source() -> None:
    source = MIGRATION_0024.read_text(encoding="utf-8")
    assert 'revision: str = "0024"' in source
    assert 'down_revision: str | Sequence[str] | None = "0023"' in source
    assert "document_reviews" in source
    assert "document_review_actions" in source
    assert "uq_document_reviews_one_open_per_document" in source
    assert "requires_secondary_approval" in source


def test_review_mutations_require_permissions() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/documents/controlled-documents/1/reviews",
                json={"assignedReviewerUserId": REVIEWER},
                headers=HEADERS,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/documents/reviews/1/start",
                json={"version": 1},
                headers=HEADERS,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/documents/reviews/1/approve",
                json={"version": 1},
                headers=HEADERS,
            ).status_code
            == 403
        )
    app.dependency_overrides.clear()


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


def _ensure_user(
    db: Session,
    user_id: str,
    email: str,
    *,
    name: str | None = None,
    status: str = "active",
    roles: tuple[str, ...] = (),
) -> uuid.UUID:
    user_uuid = uuid.UUID(user_id)
    existing = db.get(User, user_uuid)
    now = dt.datetime.now(dt.UTC)
    if existing is None:
        db.add(
            User(
                id=user_uuid,
                email=email.lower(),
                name=name or email.split("@")[0],
                status=status,
                password_hash=None,
                created_at=now,
                created_by="test",
                updated_at=now,
                updated_by="test",
            )
        )
        db.flush()
    else:
        existing.email = email.lower()
        existing.name = name or existing.name
        existing.status = status
        existing.updated_at = now
        existing.updated_by = "test"
        db.flush()
    for role in roles:
        already = db.scalar(
            select(UserRole.user_id).where(
                UserRole.user_id == user_uuid, UserRole.role_code == role
            )
        )
        if already is None:
            db.execute(
                insert(UserRole).values(
                    user_id=user_uuid, role_code=role, assigned_by="test"
                )
            )
    db.flush()
    return user_uuid


def _document(db: Session, *, secondary: bool = False):
    actor = Actor("00000000-0000-4000-8000-000000000001", dt.datetime.now(dt.UTC))
    qual = db.scalar(select(Department).where(Department.code == "QUAL"))
    assert qual is not None
    _ensure_user(
        db,
        REVIEWER,
        "reviewer@example.com",
        name="Eligible Reviewer",
        roles=("DOCUMENT_CONTROL_USER",),
    )
    _ensure_user(db, APPROVER, "approver@example.com")
    doc = create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=f"REV-{uuid.uuid4().hex[:8]}",
            title="Review Target",
            department_id=qual.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            due_next=dt.date(2026, 1, 15),
            document_owner="Owner",
            sharepoint_url="https://contoso.sharepoint.com/sites/docs/x",
            requires_secondary_approval=secondary,
        ),
        actor,
    )
    db.flush()
    return doc, actor


@requires_postgres
def test_review_lifecycle_schedule_audit_and_concurrency(db_session: Session) -> None:
    doc, actor = _document(db_session)
    reviewer = Actor(REVIEWER, dt.datetime.now(dt.UTC))

    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        actor,
    )
    db_session.commit()
    assert review.status == "scheduled"

    with pytest.raises(ReviewRuleError) as duplicate:
        create_review(
            db_session,
            doc.id,
            DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
            actor,
        )
    assert duplicate.value.error == "open_review_exists"
    db_session.rollback()

    started = start_review(
        db_session, review.id, DocumentReviewVersioned(version=review.version), reviewer
    )
    db_session.commit()
    assert started.status == "in_review"

    with_action = add_action(
        db_session,
        review.id,
        DocumentReviewActionCreate(
            version=started.version,
            description="Clarify PPE",
            existing_wording="Wear gloves",
            proposed_change="Wear gloves and goggles",
            reason_for_change="Operator feedback",
        ),
        reviewer,
    )
    db_session.commit()
    assert with_action.status == "changes_required"
    assert with_action.open_action_count == 1
    action_id = with_action.actions[0].id

    with pytest.raises(ReviewRuleError):
        prepare_signoff(
            db_session,
            review.id,
            DocumentReviewVersioned(version=with_action.version),
            reviewer,
        )
    db_session.rollback()

    resolved = resolve_action(
        db_session,
        review.id,
        action_id,
        DocumentReviewActionResolve(
            version=with_action.version, resolution_notes="Updated procedure text"
        ),
        reviewer,
    )
    db_session.commit()
    assert resolved.status == "in_review"

    ready = prepare_signoff(
        db_session,
        review.id,
        DocumentReviewVersioned(version=resolved.version),
        reviewer,
    )
    db_session.commit()

    with pytest.raises(ReviewConflictError):
        sign_off(
            db_session,
            review.id,
            DocumentReviewSignOff(
                version=resolved.version,
                revision="2",
                revision_acknowledged=True,
            ),
            reviewer,
        )
    db_session.rollback()

    prior_due = doc.due_next
    completed = sign_off(
        db_session,
        review.id,
        DocumentReviewSignOff(
            version=ready.version, revision="2", revision_acknowledged=True
        ),
        reviewer,
    )
    db_session.commit()
    assert completed.status == "completed"
    assert completed.outcome == "changes_completed"
    assert completed.revision_at_sign_off == "2"

    refreshed = get_review(db_session, review.id)
    assert refreshed.status == "completed"
    with pytest.raises(ReviewRuleError) as immutable:
        start_review(
            db_session,
            review.id,
            DocumentReviewVersioned(version=refreshed.version),
            reviewer,
        )
    assert immutable.value.error == "review_completed"
    db_session.rollback()

    doc_row = db_session.execute(
        text(
            "select last_completed_on, due_next, revision from documents.controlled_documents "
            "where id = :id"
        ),
        {"id": doc.id},
    ).one()
    assert doc_row.last_completed_on is not None
    assert doc_row.due_next is not None and doc_row.due_next > doc_row.last_completed_on
    assert doc_row.revision == "1"  # register revision unchanged
    assert prior_due == dt.date(2026, 1, 15)

    events = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.entity_type == "documents.document_review",
                AuditEvent.entity_key == f"controlled-documents/{doc.id}/reviews/{review.id}",
            )
        )
    )
    assert any(event.action == "create" for event in events)
    assert any(event.action == "update" for event in events)


@requires_postgres
def test_secondary_approval_and_http_tracker(app: FastAPI, db_session: Session) -> None:
    doc, _actor = _document(db_session, secondary=True)
    db_session.commit()
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW,
        P.DOCUMENT_CONTROL_MANAGE_REVIEWS,
        P.DOCUMENT_CONTROL_REVIEW,
        P.DOCUMENT_CONTROL_APPROVE,
        user_id=uuid.UUID(REVIEWER),
    )
    with TestClient(app) as client:
        created = client.post(
            f"/api/v1/documents/controlled-documents/{doc.id}/reviews",
            json={"assignedReviewerUserId": REVIEWER},
            headers=HEADERS,
        )
        assert created.status_code == 201, created.text
        review_id = created.json()["id"]
        version = created.json()["version"]

        started = client.post(
            f"/api/v1/documents/reviews/{review_id}/start",
            json={"version": version},
            headers=HEADERS,
        )
        assert started.status_code == 200
        version = started.json()["version"]

        prepared = client.post(
            f"/api/v1/documents/reviews/{review_id}/prepare-signoff",
            json={"version": version},
            headers=HEADERS,
        )
        assert prepared.status_code == 200
        version = prepared.json()["version"]

        signed = client.post(
            f"/api/v1/documents/reviews/{review_id}/sign-off",
            json={"version": version, "revision": "1", "revisionAcknowledged": True},
            headers=HEADERS,
        )
        assert signed.status_code == 200
        assert signed.json()["status"] == "pending_approval"
        version = signed.json()["version"]

        # Approver must differ — same user should fail.
        same = client.post(
            f"/api/v1/documents/reviews/{review_id}/approve",
            json={"version": version},
            headers=HEADERS,
        )
        assert same.status_code == 422

    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW,
        P.DOCUMENT_CONTROL_APPROVE,
        user_id=uuid.UUID(APPROVER),
    )
    with TestClient(app) as client:
        approved = client.post(
            f"/api/v1/documents/reviews/{review_id}/approve",
            json={"version": version},
            headers=HEADERS,
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "completed"

        tracker = client.get("/api/v1/documents/reviews/tracker")
        assert tracker.status_code == 200
        assert any(item["documentId"] == doc.id for item in tracker.json()["items"])

        setup = client.get("/api/v1/documents/setup")
        assert setup.json()["reviewsReady"] is True

    app.dependency_overrides.clear()


@requires_postgres
def test_eligible_reviewer_search_and_assignment_rules(
    app: FastAPI, db_session: Session
) -> None:
    doc, actor = _document(db_session)
    eligible_id = str(uuid.uuid4())
    other_eligible_id = str(uuid.uuid4())
    inactive_id = str(uuid.uuid4())
    unauthorized_id = str(uuid.uuid4())
    _ensure_user(
        db_session,
        eligible_id,
        "alice.review@example.com",
        name="Alice Reviewer",
        roles=("DOCUMENT_CONTROL_USER",),
    )
    _ensure_user(
        db_session,
        other_eligible_id,
        "bob.review@example.com",
        name="Bob Reviewer",
        roles=("DOCUMENT_CONTROL_ADMIN",),
    )
    _ensure_user(
        db_session,
        inactive_id,
        "inactive.review@example.com",
        name="Inactive Reviewer",
        status="inactive",
        roles=("DOCUMENT_CONTROL_USER",),
    )
    _ensure_user(
        db_session,
        unauthorized_id,
        "viewer.only@example.com",
        name="Viewer Only",
        roles=("VIEWER",),
    )
    db_session.commit()

    listed = list_eligible_reviewers(db_session)
    ids = {row.id for row in listed.reviewers}
    assert eligible_id in ids
    assert other_eligible_id in ids
    assert REVIEWER in ids
    assert inactive_id not in ids
    assert unauthorized_id not in ids

    searched = list_eligible_reviewers(db_session, q="alice.review")
    assert [row.id for row in searched.reviewers] == [eligible_id]
    by_name = list_eligible_reviewers(db_session, q="Bob Reviewer")
    assert [row.id for row in by_name.reviewers] == [other_eligible_id]

    with pytest.raises(ReviewRuleError) as inactive:
        create_review(
            db_session,
            doc.id,
            DocumentReviewCreate(assigned_reviewer_user_id=inactive_id),
            actor,
        )
    assert inactive.value.error == "reviewer_inactive"
    assert inactive.value.field == "assignedReviewerUserId"
    db_session.rollback()

    with pytest.raises(ReviewRuleError) as unauthorized:
        create_review(
            db_session,
            doc.id,
            DocumentReviewCreate(assigned_reviewer_user_id=unauthorized_id),
            actor,
        )
    assert unauthorized.value.error == "reviewer_not_eligible"
    assert unauthorized.value.field == "assignedReviewerUserId"
    db_session.rollback()

    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=eligible_id),
        actor,
    )
    db_session.commit()
    assert review.assigned_reviewer_user_id == eligible_id

    with pytest.raises(ReviewRuleError) as reassign_inactive:
        reassign(
            db_session,
            review.id,
            DocumentReviewReassign(version=review.version, assigned_reviewer_user_id=inactive_id),
            actor,
        )
    assert reassign_inactive.value.error == "reviewer_inactive"
    db_session.rollback()

    with pytest.raises(ReviewRuleError) as reassign_unauthorized:
        reassign(
            db_session,
            review.id,
            DocumentReviewReassign(
                version=review.version, assigned_reviewer_user_id=unauthorized_id
            ),
            actor,
        )
    assert reassign_unauthorized.value.error == "reviewer_not_eligible"
    db_session.rollback()

    moved = reassign(
        db_session,
        review.id,
        DocumentReviewReassign(
            version=review.version, assigned_reviewer_user_id=other_eligible_id
        ),
        actor,
    )
    db_session.commit()
    assert moved.assigned_reviewer_user_id == other_eligible_id

    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW,
        P.DOCUMENT_CONTROL_MANAGE_REVIEWS,
    )
    with TestClient(app) as client:
        directory = client.get("/api/v1/documents/reviewers?q=alice.review")
        assert directory.status_code == 200, directory.text
        payload = directory.json()["reviewers"]
        assert len(payload) == 1
        assert payload[0]["id"] == eligible_id
        assert payload[0]["email"] == "alice.review@example.com"

        forbidden = client.post(
            f"/api/v1/documents/reviews/{review.id}/reassign",
            json={"version": moved.version, "assignedReviewerUserId": unauthorized_id},
            headers=HEADERS,
        )
        assert forbidden.status_code == 422
        assert forbidden.json()["detail"]["error"] == "reviewer_not_eligible"
    app.dependency_overrides.clear()


@requires_postgres
def test_create_review_defaults_employee_window_not_anniversary(
    db_session: Session,
) -> None:
    from app.documents.reference import EMPLOYEE_REVIEW_WINDOW_DAYS
    from app.safety.site_calendar import site_today

    doc, actor = _document(db_session)
    anniversary = doc.due_next
    assert anniversary == dt.date(2026, 1, 15)

    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        actor,
    )
    db_session.commit()
    today = site_today(actor.now)
    assert review.due_date == today + dt.timedelta(days=EMPLOYEE_REVIEW_WINDOW_DAYS)
    from app.documents.models import ControlledDocument

    reloaded = db_session.get(ControlledDocument, doc.id)
    assert reloaded is not None
    assert reloaded.due_next == anniversary


@requires_postgres
def test_create_review_with_group_opens_initial_round(
    db_session: Session,
) -> None:
    from sqlalchemy import select

    from app.documents.models import ReviewGroup, ReviewGroupMember
    from app.documents.roster_service import create_employee
    from app.documents.schemas import ReviewEmployeeCreate

    doc, actor = _document(db_session)
    employee = create_employee(
        db_session,
        ReviewEmployeeCreate(
            full_name="Create Round Operator",
            employee_number=f"CR-{uuid.uuid4().hex[:6]}",
            source_system="MANUAL",
            shift="A",
            functional_area="Reaction",
        ),
        actor,
    )
    group = db_session.scalar(select(ReviewGroup).where(ReviewGroup.code == "A_REACTION"))
    assert group is not None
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
    db_session.flush()

    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(
            assigned_reviewer_user_id=REVIEWER,
            group_ids=[group.id],
        ),
        actor,
    )
    db_session.commit()
    assert review.status == "scheduled"
    assert review.review_rounds
    assert len(review.review_rounds) == 1
    round0 = review.review_rounds[0]
    assert round0.kind == "initial"
    assert round0.status == "open"
    assert round0.due_date == review.due_date
    names = {row.full_name for row in round0.employee_assignments}
    assert "Create Round Operator" in names
    assert any(g.group_code == "A_REACTION" for g in round0.group_assignments)
