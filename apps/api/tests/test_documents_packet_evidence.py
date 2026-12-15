"""SOP upload + complete Production packet (filesystem evidence)."""

from __future__ import annotations

import base64
import datetime as dt
import io
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from postgres_support import requires_postgres
from principals import as_user
from pypdf import PdfReader, PdfWriter
from sqlalchemy import Engine, insert, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.auth.models import User, UserRole
from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.models import Department, DocumentReviewRound, ReviewEmployeeAssignment
from app.documents.packet_evidence_service import (
    PacketEvidenceError,
    render_complete_packet,
    upload_sop_copy,
)
from app.documents.register_service import create_controlled_document
from app.documents.review_service import create_review
from app.documents.roster_service import create_employee
from app.documents.schemas import ControlledDocumentCreate, DocumentReviewCreate, ReviewEmployeeCreate
from app.documents.service import Actor
from app.main import create_app
from fastapi.testclient import TestClient

P = Permission
SAMPLE_DIR = Path(__file__).parents[1] / ".tmp_pdf_inspect" / "complete_packet_samples"


def _actor() -> Actor:
    return Actor(actor_id="00000000-0000-4000-8000-000000000167", now=dt.datetime.now(dt.UTC))


def _minimal_pdf(*, title: str = "SOP evidence") -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.add_metadata({"/Title": title})
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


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


def _seed_review(db: Session) -> tuple[int, int, uuid.UUID]:
    reviewer = uuid.UUID("00000000-0000-4000-8000-000000000168")
    now = dt.datetime.now(dt.UTC)
    if db.get(User, reviewer) is None:
        db.add(
            User(
                id=reviewer,
                email="sop-evidence@example.com",
                name="SOP Evidence Reviewer",
                status="active",
                password_hash=None,
                created_at=now,
                created_by="test",
                updated_at=now,
                updated_by="test",
            )
        )
        db.flush()
        db.execute(
            insert(UserRole).values(
                user_id=reviewer, role_code="DOCUMENT_CONTROL_USER", assigned_by="test"
            )
        )
    actor = _actor()
    prod = db.scalar(select(Department).where(Department.code == "PROD"))
    assert prod is not None
    emp = create_employee(
        db,
        ReviewEmployeeCreate(
            first_name="Casey",
            last_name="Packet",
            source_system="MANUAL",
            employee_number=f"SOP-{uuid.uuid4().hex[:6].upper()}",
            shift="A",
            functional_area="Finishing",
        ),
        actor,
    )
    document = create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=f"SOP-EV-{uuid.uuid4().hex[:8].upper()}",
            title="Complete Packet Evidence Procedure",
            document_type="sop",
            department_id=prod.id,
            revision="C",
            review_frequency_days=365,
            due_next=dt.date(2027, 2, 1),
            document_owner="Pat",
            sharepoint_url="https://contoso.sharepoint.com/sites/sop/evidence.docx",
        ),
        actor,
    )
    review = create_review(
        db,
        document.id,
        DocumentReviewCreate(
            assigned_reviewer_user_id=str(reviewer),
            due_date=dt.date.today() + dt.timedelta(days=14),
            employee_ids=[emp.id],
            notify=False,
        ),
        actor,
    )
    review_round = db.scalar(
        select(DocumentReviewRound).where(DocumentReviewRound.review_id == review.id)
    )
    assert review_round is not None
    assert (
        db.scalar(
            select(ReviewEmployeeAssignment).where(
                ReviewEmployeeAssignment.round_id == review_round.id
            )
        )
        is not None
    )
    return review.id, review_round.id, reviewer


def test_reject_docm_and_require_confirmation(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        session_cookie_secure=False,
        documents_evidence_dir=str(tmp_path),
    )
    with pytest.raises(PacketEvidenceError) as missing:
        upload_sop_copy(
            Session(),  # unused; fails before DB
            review_id=1,
            round_id=1,
            filename="x.pdf",
            content=_minimal_pdf(),
            confirmed_current_copy=False,
            user_confirmed_revision=None,
            actor=_actor(),
            settings=settings,
        )
    assert missing.value.error == "confirmation_required"

    with pytest.raises(PacketEvidenceError) as macro:
        upload_sop_copy(
            Session(),
            review_id=1,
            round_id=1,
            filename="macro.docm",
            content=b"PK\x03\x04not-a-real-docx",
            confirmed_current_copy=True,
            user_confirmed_revision=None,
            actor=_actor(),
            settings=settings,
        )
    assert macro.value.error == "macro_enabled_rejected"


@requires_postgres
def test_upload_pdf_and_merge_complete_packet(
    db_session: Session,
    maker: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    review_id, round_id, reviewer = _seed_review(db_session)
    settings = Settings(
        _env_file=None,
        environment="test",
        session_cookie_secure=False,
        documents_evidence_dir=str(tmp_path),
    )
    actor = _actor()
    out = upload_sop_copy(
        db_session,
        review_id=review_id,
        round_id=round_id,
        filename="current-sop.pdf",
        content=_minimal_pdf(title="Uploaded SOP"),
        confirmed_current_copy=True,
        user_confirmed_revision="C",
        actor=actor,
        settings=settings,
    )
    assert out.status == "ready"
    assert out.complete_packet_ready is True
    assert out.original_filename == "current-sop.pdf"
    stored = tmp_path / "reviews" / str(review_id) / "rounds" / str(round_id) / "sop-source.pdf"
    assert stored.is_file()
    assert stored.read_bytes().startswith(b"%PDF")

    principal = as_user(
        P.DOCUMENT_CONTROL_VIEW,
        P.DOCUMENT_CONTROL_EXPORT,
        P.DOCUMENT_CONTROL_MANAGE_REVIEWS,
    )
    complete = render_complete_packet(
        db_session,
        review_id=review_id,
        round_id=round_id,
        principal=principal,
        settings=settings,
    )
    assert complete.body.startswith(b"%PDF")
    assert "complete-packet" in complete.filename
    pages = len(PdfReader(io.BytesIO(complete.body)).pages)
    assert pages >= 3  # cover + feedback + SOP
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    (SAMPLE_DIR / "complete_packet_merged.pdf").write_bytes(complete.body)

    app = create_app()
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(module, "get_sessionmaker"):
            monkeypatch.setattr(module, "get_sessionmaker", lambda m=maker: m)
    monkeypatch.setattr("app.documents.packet_evidence_service.get_settings", lambda: settings)
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_user_principal] = lambda: principal
    with TestClient(app) as client:
        blocked = client.get(
            f"/api/v1/documents/reviews/{review_id}/pdf",
            params={"type": "complete-packet"},
        )
        assert blocked.status_code == 422

        ok = client.get(
            f"/api/v1/documents/reviews/{review_id}/pdf",
            params={"type": "complete-packet", "roundId": round_id},
        )
        assert ok.status_code == 200, ok.text
        assert ok.content.startswith(b"%PDF")

        meta = client.get(f"/api/v1/documents/reviews/{review_id}/rounds/{round_id}/sop-copy")
        assert meta.status_code == 200
        assert meta.json()["originalFilename"] == "current-sop.pdf"

        replace = client.post(
            f"/api/v1/documents/reviews/{review_id}/rounds/{round_id}/sop-copy",
            json={
                "fileName": "replacement.pdf",
                "fileBase64": base64.b64encode(_minimal_pdf(title="Replacement")).decode(),
                "confirmedCurrentCopy": True,
                "userConfirmedRevision": "C",
            },
        )
        assert replace.status_code == 201, replace.text
        assert replace.json()["originalFilename"] == "replacement.pdf"

        denied = client.post(
            f"/api/v1/documents/reviews/{review_id}/rounds/{round_id}/sop-copy",
            json={
                "fileName": "nope.pdf",
                "fileBase64": base64.b64encode(_minimal_pdf()).decode(),
                "confirmedCurrentCopy": False,
            },
        )
        assert denied.status_code == 422

    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as viewer:
        forbidden = viewer.post(
            f"/api/v1/documents/reviews/{review_id}/rounds/{round_id}/sop-copy",
            json={
                "fileName": "viewer.pdf",
                "fileBase64": base64.b64encode(_minimal_pdf()).decode(),
                "confirmedCurrentCopy": True,
            },
        )
        assert forbidden.status_code == 403
        del reviewer  # silence unused if future refactors


@requires_postgres
def test_complete_packet_requires_sop(
    db_session: Session, tmp_path: Path
) -> None:
    review_id, round_id, _ = _seed_review(db_session)
    settings = Settings(
        _env_file=None,
        environment="test",
        session_cookie_secure=False,
        documents_evidence_dir=str(tmp_path),
    )
    principal = as_user(P.DOCUMENT_CONTROL_VIEW, P.DOCUMENT_CONTROL_EXPORT)
    with pytest.raises(PacketEvidenceError) as error:
        render_complete_packet(
            db_session,
            review_id=review_id,
            round_id=round_id,
            principal=principal,
            settings=settings,
        )
    assert error.value.error == "sop_required"
