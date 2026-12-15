"""Review packet template admin + SAMPLE preview PDF."""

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
from sqlalchemy import Engine
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.packet_template_service import (
    get_production_template,
    render_template_preview_pdf,
    reset_production_template_to_defaults,
    update_production_template,
)
from app.documents.production_review_pdf import default_packet_template_settings
from app.documents.schemas import ReviewPacketTemplateUpdate
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION_0041 = next(VERSIONS.glob("*-0041_document_control_review_packet_template.py"))


def test_migration_0041_is_additive() -> None:
    source = MIGRATION_0041.read_text(encoding="utf-8")
    assert 'revision: str = "0041"' in source
    assert 'down_revision: str | Sequence[str] | None = "0040"' in source
    assert "review_packet_templates" in source
    assert "production" in source


def test_sample_preview_pdf_without_review_id() -> None:
    result = render_template_preview_pdf(settings=default_packet_template_settings())
    assert result.body.startswith(b"%PDF")
    assert "SAMPLE" in result.filename.upper() or "TEMPLATE" in result.filename.upper()
    text = result.body.decode("latin-1", errors="replace")
    assert "SAMPLE / TEMPLATE PREVIEW" in text
    assert "SAMPLE-SOP-0001" in text
    assert "Angie" in text
    assert "Balderaz" in text
    assert "Change Requested" in text
    assert "Day Supervisor Reviewed" in text


def test_sample_preview_respects_column_and_feedback_settings() -> None:
    from dataclasses import replace

    settings = replace(
        default_packet_template_settings(),
        show_shift=False,
        show_employee_number=False,
        feedback_entries_per_page=3,
        default_extra_feedback_pages=1,
        show_moc_section=False,
        packet_title="Custom Packet Title",
        review_instructions="Sample instruction line for operators.",
    )
    result = render_template_preview_pdf(settings=settings)
    text = result.body.decode("latin-1", errors="replace")
    assert "Custom Packet Title" in text
    assert "Sample instruction line" in text
    assert "MOC Required" not in text
    assert result.page_count >= 3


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


@pytest.fixture
def app(maker: sessionmaker[Session], db_session: Session, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    from app.documents import router as documents_router

    application = create_app()
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(module, "get_sessionmaker"):
            monkeypatch.setattr(module, "get_sessionmaker", lambda m=maker: m)
    application.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, environment="test", session_cookie_secure=False
    )

    def _db():
        yield db_session

    application.dependency_overrides[documents_router.get_db] = _db
    return application


def _actor() -> Actor:
    return Actor(actor_id="00000000-0000-4000-8000-000000000077", now=dt.datetime.now(dt.UTC))


@requires_postgres
def test_template_get_update_reset_and_auth(app: FastAPI, db_session: Session) -> None:
    loaded = get_production_template(db_session)
    assert loaded.code == "production"
    assert loaded.packet_title

    updated = update_production_template(
        db_session,
        ReviewPacketTemplateUpdate(
            packet_title="Updated Annual Review Packet",
            review_instructions="Read carefully.",
            show_shift=True,
            show_employee_name=True,
            show_employee_number=True,
            show_signature=True,
            show_completion_date=False,
            feedback_entries_per_page=8,
            default_extra_feedback_pages=2,
            show_moc_section=True,
            show_rfc_field=False,
            show_moc_number_field=True,
            show_training_id_field=True,
        ),
        _actor(),
    )
    db_session.flush()
    assert updated.packet_title == "Updated Annual Review Packet"
    assert updated.default_extra_feedback_pages == 2
    assert updated.show_rfc_field is False

    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_ADMIN)
    with TestClient(app) as client:
        ok = client.get("/api/v1/documents/admin/review-packet-templates/production")
        assert ok.status_code == 200, ok.text
        assert ok.json()["packetTitle"] == "Updated Annual Review Packet"

        preview = client.post(
            "/api/v1/documents/admin/review-packet-templates/production/preview",
            json={"draft": None, "extraFeedbackPages": 1},
            headers=HEADERS,
        )
        assert preview.status_code == 200, preview.text
        assert preview.content.startswith(b"%PDF")
        assert b"SAMPLE / TEMPLATE PREVIEW" in preview.content

        draft_preview = client.post(
            "/api/v1/documents/admin/review-packet-templates/production/preview",
            json={
                "draft": {
                    "packetTitle": "Draft Only Title",
                    "reviewInstructions": None,
                    "showShift": True,
                    "showEmployeeName": True,
                    "showEmployeeNumber": True,
                    "showSignature": True,
                    "showCompletionDate": True,
                    "feedbackEntriesPerPage": 5,
                    "defaultExtraFeedbackPages": 0,
                    "showMocSection": True,
                    "showRfcField": True,
                    "showMocNumberField": True,
                    "showTrainingIdField": True,
                }
            },
            headers=HEADERS,
        )
        assert draft_preview.status_code == 200
        assert b"Draft Only Title" in draft_preview.content

    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as denied:
        assert (
            denied.put(
                "/api/v1/documents/admin/review-packet-templates/production",
                json={"packetTitle": "Nope"},
                headers=HEADERS,
            ).status_code
            == 403
        )
        assert (
            denied.post(
                "/api/v1/documents/admin/review-packet-templates/production/preview",
                json={},
                headers=HEADERS,
            ).status_code
            == 403
        )

    reset = reset_production_template_to_defaults(db_session, confirm=True, actor=_actor())
    db_session.flush()
    assert reset.packet_title == default_packet_template_settings().packet_title
    assert reset.default_extra_feedback_pages == 0
