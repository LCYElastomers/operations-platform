"""DOCCTRL-060: review PDFs and Document Control management reports."""

from __future__ import annotations

import datetime as dt
import io
import sys
import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Connection, Engine, insert, select
from sqlalchemy.orm import Session, joinedload, sessionmaker

from app.audit.models import AuditEvent
from app.auth.models import User, UserRole
from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.models import (
    ControlledDocument,
    Department,
    DocumentReview,
    DocumentReviewAction,
)
from app.documents.register_service import create_controlled_document
from app.documents.review_pdf import (
    build_review_pdf_filename,
    render_review_pdf,
    sanitize_sharepoint_link,
)
from app.documents.schemas import ControlledDocumentCreate
from app.documents.service import Actor
from app.main import create_app
from app.reports.catalog import REPORTS
from app.safety.site_calendar import site_today

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
REVIEWER = "00000000-0000-4000-8000-000000000041"
APPROVER = "00000000-0000-4000-8000-000000000042"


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


class _FlushCommitSession:
    """Wraps the test session so export ``commit()`` only flushes the outer transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def __getattr__(self, name: str):
        return getattr(self._session, name)

    def commit(self) -> None:
        self._session.flush()

    def __enter__(self) -> Session:
        return self  # type: ignore[return-value]

    def __exit__(self, *args: object) -> None:
        return None


@pytest.fixture
def app(
    maker: sessionmaker[Session], db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> FastAPI:
    from app.documents import router as documents_router
    from app.reports import router as report_router

    application = create_app()
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(module, "get_sessionmaker"):
            monkeypatch.setattr(module, "get_sessionmaker", lambda m=maker: m)
    application.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, environment="test", session_cookie_secure=False
    )
    wrapped = _FlushCommitSession(db_session)

    def _db():
        yield db_session

    application.dependency_overrides[documents_router.get_db] = _db
    application.dependency_overrides[documents_router.review_export_sessions] = lambda: (
        lambda: wrapped
    )
    application.dependency_overrides[report_router.report_sessions] = lambda: lambda: wrapped
    return application


def _ensure_user(db: Session, user_id: str, email: str, *, roles: tuple[str, ...] = ()) -> None:
    user_uuid = uuid.UUID(user_id)
    if db.get(User, user_uuid) is None:
        now = dt.datetime.now(dt.UTC)
        db.add(
            User(
                id=user_uuid,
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
    for role in roles:
        exists = db.scalar(
            select(UserRole.user_id).where(
                UserRole.user_id == user_uuid, UserRole.role_code == role
            )
        )
        if exists is None:
            db.execute(
                insert(UserRole).values(user_id=user_uuid, role_code=role, assigned_by="test")
            )
    db.flush()


def _dept(db: Session, code: str = "QUAL") -> Department:
    row = db.scalar(select(Department).where(Department.code == code))
    assert row is not None
    return row


def _doc(db: Session, *, number: str, department: Department, due_next: dt.date | None):
    actor = Actor("00000000-0000-4000-8000-000000000001", dt.datetime.now(dt.UTC))
    return create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=number,
            title=f"Title for {number}",
            department_id=department.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            due_next=due_next,
            document_owner="Owner",
            sharepoint_url="https://contoso.sharepoint.com/sites/docs/x",
        ),
        actor,
    )


def test_sanitize_sharepoint_and_filenames() -> None:
    assert sanitize_sharepoint_link("https://contoso.sharepoint.com/a") is not None
    assert sanitize_sharepoint_link("http://evil.example/a") is None
    assert sanitize_sharepoint_link("javascript:alert(1)") is None
    assert build_review_pdf_filename("SOP 100.1", "packet", is_draft=True).endswith(
        "-packet-DRAFT.pdf"
    )
    assert "DRAFT" not in build_review_pdf_filename("SOP-1", "review-sheet", is_draft=False)


def test_document_report_keys_are_registered() -> None:
    for key in (
        "document-register",
        "document-overdue-reviews",
        "document-upcoming-reviews",
        "document-department-compliance",
        "document-completed-reviews",
    ):
        assert key in REPORTS
        assert P.DOCUMENT_CONTROL_EXPORT in REPORTS[key].permissions


def test_review_pdf_requires_export_permission() -> None:
    application = create_app()
    application.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(application) as client:
        assert client.get("/api/v1/documents/reviews/1/pdf?type=review-sheet").status_code == 403
    application.dependency_overrides.clear()


@requires_postgres
def test_review_pdfs_and_management_reports(app: FastAPI, db_session: Session) -> None:
    _ensure_user(
        db_session, REVIEWER, "export.reviewer@example.com", roles=("DOCUMENT_CONTROL_USER",)
    )
    _ensure_user(
        db_session, APPROVER, "export.approver@example.com", roles=("DOCUMENT_CONTROL_ADMIN",)
    )
    today = site_today(dt.datetime.now(dt.UTC))
    qual = _dept(db_session, "QUAL")
    prod = _dept(db_session, "PROD")
    suffix = uuid.uuid4().hex[:8]
    current = _doc(
        db_session,
        number=f"PDF-CUR-{suffix}",
        department=qual,
        due_next=today + dt.timedelta(days=60),
    )
    overdue = _doc(
        db_session,
        number=f"PDF-OVER-{suffix}",
        department=prod,
        due_next=today - dt.timedelta(days=3),
    )
    db_session.flush()

    now = dt.datetime.now(dt.UTC)
    actor = Actor("00000000-0000-4000-8000-000000000001", now)
    completed = DocumentReview(
        document_id=current.id,
        status="completed",
        assigned_reviewer_user_id=REVIEWER,
        due_date=today - dt.timedelta(days=40),
        frequency_days_snapshot=365,
        started_at=now - dt.timedelta(days=5),
        outcome="changes_completed",
        general_findings="Findings " + ("long " * 80),
        operator_feedback_summary="Feedback line\n" * 40,
        additional_notes="Notes",
        revision_at_sign_off="HIST-REV-9",
        revision_verified=True,
        signed_off_by=REVIEWER,
        signed_off_at=now - dt.timedelta(days=1),
        requires_secondary_approval=True,
        secondary_approver=APPROVER,
        secondary_approved_at=now,
        completed_at=now,
        version=3,
        created_at=now,
        created_by=actor.actor_id,
        updated_at=now,
        updated_by=actor.actor_id,
    )
    db_session.add(completed)
    db_session.flush()
    db_session.add(
        DocumentReviewAction(
            review_id=completed.id,
            description="Update PPE",
            existing_wording="Wear gloves",
            proposed_change="Wear gloves and goggles",
            reason_for_change="Operator feedback",
            status="resolved",
            resolution_notes="Updated",
            resolved_by=REVIEWER,
            resolved_at=now,
            created_at=now,
            created_by=actor.actor_id,
            updated_at=now,
            updated_by=actor.actor_id,
        )
    )
    db_session.add(
        DocumentReviewAction(
            review_id=completed.id,
            description="Clarify torque",
            existing_wording="Tighten",
            proposed_change="Tighten to 12 Nm",
            reason_for_change="Calibration",
            status="resolved",
            resolution_notes="Done",
            resolved_by=REVIEWER,
            resolved_at=now,
            created_at=now,
            created_by=actor.actor_id,
            updated_at=now,
            updated_by=actor.actor_id,
        )
    )
    draft = DocumentReview(
        document_id=overdue.id,
        status="in_review",
        assigned_reviewer_user_id=REVIEWER,
        due_date=today - dt.timedelta(days=3),
        frequency_days_snapshot=365,
        started_at=now,
        general_findings="Draft findings",
        version=1,
        created_at=now,
        created_by=actor.actor_id,
        updated_at=now,
        updated_by=actor.actor_id,
    )
    db_session.add(draft)
    # Live register revision must not replace historical sign-off revision.
    live = db_session.get(ControlledDocument, current.id)
    assert live is not None
    live.revision = "LIVE-99"
    live.due_next = today + dt.timedelta(days=400)
    db_session.flush()

    loaded = (
        db_session.scalars(
            select(DocumentReview)
            .where(DocumentReview.id == completed.id)
            .options(
                joinedload(DocumentReview.document).joinedload(ControlledDocument.department),
                joinedload(DocumentReview.actions),
            )
        )
        .unique()
        .one()
    )

    names = {REVIEWER: "Export Reviewer", APPROVER: "Export Approver"}
    sheet = render_review_pdf(loaded, "review-sheet", names=names)
    assert sheet.body.startswith(b"%PDF")
    assert sheet.is_draft is False
    assert b"HIST-REV-9" in sheet.body
    assert b"LIVE-99" not in sheet.body
    assert completed.due_date.isoformat().encode() in sheet.body

    change_form = render_review_pdf(loaded, "change-form", names=names)
    assert b"Change Request 1" in change_form.body
    assert b"Change Request 2" in change_form.body
    packet = render_review_pdf(loaded, "packet", names=names)
    assert len(packet.body) > len(sheet.body)

    draft_loaded = (
        db_session.scalars(
            select(DocumentReview)
            .where(DocumentReview.id == draft.id)
            .options(
                joinedload(DocumentReview.document).joinedload(ControlledDocument.department),
                joinedload(DocumentReview.actions),
            )
        )
        .unique()
        .one()
    )
    draft_pdf = render_review_pdf(draft_loaded, "packet", names=names)
    assert draft_pdf.is_draft is True
    assert b"DRAFT" in draft_pdf.body
    assert "DRAFT" in draft_pdf.filename
    empty_changes = render_review_pdf(draft_loaded, "change-form", names=names)
    assert b"No changes were requested during this review." in empty_changes.body

    # Invalid sharepoint remains visible as plain text but is not linkified.
    # Mutate only for render — DB check constraint requires https on flush.
    original_url = draft_loaded.document.sharepoint_url
    with db_session.no_autoflush:
        draft_loaded.document.sharepoint_url = "http://insecure.example/doc"
        bad_link = render_review_pdf(draft_loaded, "review-sheet", names=names)
        draft_loaded.document.sharepoint_url = original_url
    assert b"http://insecure.example/doc" in bad_link.body
    assert sanitize_sharepoint_link("http://insecure.example/doc") is None

    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW,
        P.DOCUMENT_CONTROL_EXPORT,
    )
    with TestClient(app) as client:
        response = client.get(
            f"/api/v1/documents/reviews/{completed.id}/pdf",
            params={"type": "packet"},
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("application/pdf")
        assert response.headers["cache-control"] == "no-store"
        assert "HIST-REV-9" in response.content.decode("latin-1", errors="ignore")

        bad_type = client.get(
            f"/api/v1/documents/reviews/{completed.id}/pdf",
            params={"type": "nope"},
        )
        assert bad_type.status_code == 422

        for key in (
            "document-register",
            "document-overdue-reviews",
            "document-upcoming-reviews",
            "document-department-compliance",
            "document-completed-reviews",
        ):
            exported = client.post(
                f"/api/v1/reports/{key}/export",
                json={"format": "xlsx", "period": {"mode": "all"}, "filters": {"status": "active"}},
                headers=HEADERS,
            )
            assert exported.status_code == 200, exported.text
            book = load_workbook(io.BytesIO(exported.content))
            assert book.sheetnames

        pdf_report = client.post(
            "/api/v1/reports/document-department-compliance/export",
            json={"format": "pdf", "period": {"mode": "all"}, "filters": {}},
            headers=HEADERS,
        )
        assert pdf_report.status_code == 200
        assert pdf_report.content.startswith(b"%PDF")

        formula = client.post(
            "/api/v1/reports/document-register/export",
            json={"format": "xlsx", "period": {"mode": "all"}, "filters": {"status": "active"}},
            headers=HEADERS,
        )
        assert formula.status_code == 200

    db_session.expire_all()
    events = list(
        db_session.scalars(select(AuditEvent).where(AuditEvent.entity_type == "core.report_export"))
    )
    keys = [event.entity_key for event in events]
    assert any(
        event.entity_key and "document-review-packet" in event.entity_key for event in events
    ), keys
    app.dependency_overrides.clear()
