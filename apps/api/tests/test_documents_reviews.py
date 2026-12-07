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
from sqlalchemy import Connection, Engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.audit.models import AuditEvent
from app.auth.models import User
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
    prepare_signoff,
    resolve_action,
    sign_off,
    start_review,
)
from app.documents.schemas import (
    ControlledDocumentCreate,
    DocumentReviewActionCreate,
    DocumentReviewActionResolve,
    DocumentReviewCreate,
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


def _ensure_user(db: Session, user_id: str, email: str) -> None:
    existing = db.get(User, uuid.UUID(user_id))
    if existing is not None:
        return
    now = dt.datetime.now(dt.UTC)
    db.add(
        User(
            id=uuid.UUID(user_id),
            email=email.lower(),
            name=email.split("@")[0],
            status="active",
            password_hash=None,
            created_at=now,
            created_by="test",
            updated_at=now,
            updated_by="test",
        )
    )
    db.flush()


def _document(db: Session, *, secondary: bool = False):
    actor = Actor("00000000-0000-4000-8000-000000000001", dt.datetime.now(dt.UTC))
    qual = db.scalar(select(Department).where(Department.code == "QUAL"))
    assert qual is not None
    _ensure_user(db, REVIEWER, "reviewer@example.com")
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
