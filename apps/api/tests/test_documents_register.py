"""DOCCTRL-030: controlled-document register rules, permissions and API."""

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
from app.documents.models import Department
from app.documents.register_service import (
    DocumentConflictError,
    DocumentRuleError,
    archive_controlled_document,
    create_controlled_document,
    list_controlled_documents,
    normalize_document_number_key,
    restore_controlled_document,
    review_compliance,
    update_controlled_document,
    validate_sharepoint_url,
)
from app.documents.schemas import (
    ControlledDocumentArchive,
    ControlledDocumentCreate,
    ControlledDocumentRestore,
    ControlledDocumentUpdate,
)
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
MIGRATION_0023 = next(
    (Path(__file__).parents[1] / "alembic" / "versions").glob(
        "*-0023_document_control_register.py"
    )
)
ACTOR_ID = "00000000-0000-4000-8000-000000000001"


def test_review_compliance_calculations() -> None:
    today = dt.date(2026, 6, 15)
    assert review_compliance(None, today=today) == "unscheduled"
    assert review_compliance(dt.date(2026, 6, 14), today=today) == "overdue"
    assert review_compliance(dt.date(2026, 6, 15), today=today) == "due_soon"
    assert review_compliance(dt.date(2026, 7, 15), today=today) == "due_soon"
    assert review_compliance(dt.date(2026, 7, 16), today=today) == "current"


def test_sharepoint_url_requires_https() -> None:
    assert validate_sharepoint_url(None) is None
    assert validate_sharepoint_url("  ") is None
    assert validate_sharepoint_url("https://contoso.sharepoint.com/sites/docs/a")
    with pytest.raises(DocumentRuleError) as http:
        validate_sharepoint_url("http://contoso.sharepoint.com/x")
    assert http.value.error == "sharepoint_url_invalid"
    with pytest.raises(DocumentRuleError):
        validate_sharepoint_url("ftp://files.example/x")


def test_document_number_key_normalizes_whitespace_and_case() -> None:
    assert normalize_document_number_key("  Sop 100.1  ") == "sop 100.1"


def test_register_migration_is_additive() -> None:
    source = MIGRATION_0023.read_text(encoding="utf-8")
    assert 'revision: str = "0023"' in source
    assert 'down_revision: str | Sequence[str] | None = "0022"' in source
    assert "controlled_documents" in source
    assert "document_reviews" not in source
    assert "INSERT INTO" not in source.upper()


def test_mutations_require_document_permissions() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/documents/controlled-documents",
                json={"documentNumber": "1", "title": "T", "departmentId": 1},
                headers=HEADERS,
            ).status_code
            == 403
        )
        assert (
            client.patch(
                "/api/v1/documents/controlled-documents/1",
                json={"version": 1, "documentNumber": "1", "title": "T", "departmentId": 1},
                headers=HEADERS,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/documents/controlled-documents/1/archive",
                json={"version": 1, "reason": "done"},
                headers=HEADERS,
            ).status_code
            == 403
        )
    app.dependency_overrides.clear()


def test_quality_safety_paths_unaffected_by_register_router() -> None:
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


def _dept(db: Session) -> Department:
    row = db.scalar(select(Department).where(Department.code == "QUAL"))
    assert row is not None
    return row


def _create(
    db: Session,
    *,
    number: str = "SOP-100.1",
    dept: Department | None = None,
    document_type: str = "sop",
    due_next: dt.date | None = None,
    url: str | None = "https://contoso.sharepoint.com/sites/docs/SOP-100",
) -> object:
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))
    department = dept or _dept(db)
    return create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=number,
            title="Quality SOP",
            department_id=department.id,
            document_type=document_type,
            revision="1",
            review_frequency_days=365,
            due_next=due_next,
            document_owner="Jane Owner",
            sharepoint_url=url,
        ),
        actor,
    )


@requires_postgres
def test_document_lifecycle_duplicate_audit_and_concurrency(db_session: Session) -> None:
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))
    today = dt.date(2026, 6, 15)
    qual = _dept(db_session)
    prod = db_session.scalar(select(Department).where(Department.code == "PROD"))
    assert prod is not None

    created = _create(db_session, due_next=dt.date(2026, 5, 1))
    db_session.commit()
    assert created.document_type == "sop"
    assert created.department_code == "QUAL"
    assert created.review_compliance == "overdue"

    with pytest.raises(DocumentRuleError) as duplicate:
        _create(db_session, number="sop-100.1")
    assert duplicate.value.error == "document_number_duplicate"
    db_session.rollback()

    # Same number allowed in another department.
    other = _create(db_session, number="SOP-100.1", dept=prod, due_next=None)
    db_session.commit()
    assert other.department_code == "PROD"
    assert other.review_compliance == "unscheduled"

    with pytest.raises(DocumentRuleError) as bad_type:
        create_controlled_document(
            db_session,
            ControlledDocumentCreate(
                document_number="X-1",
                title="Bad",
                department_id=qual.id,
                document_type="unknown",
                revision="1",
                document_owner="Owner",
            ),
            actor,
        )
    assert bad_type.value.error == "document_type_invalid"
    db_session.rollback()

    with pytest.raises(DocumentRuleError) as schedule:
        update_controlled_document(
            db_session,
            created.id,
            ControlledDocumentUpdate(
                version=created.version,
                document_number=created.document_number,
                title=created.title,
                department_id=created.department_id,
                document_type=created.document_type,
                revision=created.revision,
                review_frequency_days=created.review_frequency_days,
                due_next=dt.date(2026, 8, 1),
                document_owner=created.document_owner,
                sharepoint_url=created.sharepoint_url,
                status=created.status,
            ),
            actor,
        )
    assert schedule.value.error == "schedule_change_reason_required"
    db_session.rollback()

    updated = update_controlled_document(
        db_session,
        created.id,
        ControlledDocumentUpdate(
            version=created.version,
            document_number=created.document_number,
            title="Quality SOP Revised",
            department_id=created.department_id,
            document_type=created.document_type,
            revision="2",
            review_frequency_days=365,
            due_next=dt.date(2026, 8, 1),
            document_owner=created.document_owner,
            sharepoint_url=created.sharepoint_url,
            status=created.status,
            schedule_change_reason="Aligned with annual cycle",
        ),
        actor,
    )
    db_session.commit()
    assert updated.revision == "2"
    assert updated.version == created.version + 1

    with pytest.raises(DocumentConflictError):
        update_controlled_document(
            db_session,
            created.id,
            ControlledDocumentUpdate(
                version=created.version,
                document_number=created.document_number,
                title="Stale",
                department_id=created.department_id,
                document_type=created.document_type,
                revision="2",
                review_frequency_days=365,
                due_next=updated.due_next,
                document_owner=created.document_owner,
                sharepoint_url=created.sharepoint_url,
                status=created.status,
            ),
            actor,
        )
    db_session.rollback()

    archived = archive_controlled_document(
        db_session,
        created.id,
        ControlledDocumentArchive(version=updated.version, reason="Superseded"),
        actor,
    )
    db_session.commit()
    assert archived.status == "archived"
    active_only = list_controlled_documents(db_session, status="active", today=today)
    assert all(row.id != created.id for row in active_only.documents)

    restored = restore_controlled_document(
        db_session,
        created.id,
        ControlledDocumentRestore(version=archived.version),
        actor,
    )
    db_session.commit()
    assert restored.status == "active"
    assert restored.archive_reason is None

    events = list(
        db_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.entity_type == "documents.controlled_document")
            .where(AuditEvent.entity_key == f"controlled-documents/{created.id}")
            .order_by(AuditEvent.id)
        )
    )
    assert events[0].action == "create"
    assert any(event.action == "update" for event in events[1:])


@requires_postgres
def test_register_http_flow(app: FastAPI, db_session: Session) -> None:
    qual = _dept(db_session)
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW,
        P.DOCUMENT_CONTROL_CREATE,
        P.DOCUMENT_CONTROL_EDIT,
        P.DOCUMENT_CONTROL_ARCHIVE,
    )
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/documents/controlled-documents",
            json={
                "documentNumber": "WI-9",
                "title": "Line Clearance",
                "departmentId": qual.id,
                "documentType": "work_instruction",
                "revision": "A",
                "reviewFrequencyDays": 180,
                "dueNext": "2026-01-01",
                "documentOwner": "Ops Lead",
                "sharepointUrl": "https://contoso.sharepoint.com/sites/docs/WI-9",
            },
            headers=HEADERS,
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["documentType"] == "work_instruction"
        assert body["reviewCompliance"] in {
            "current",
            "due_soon",
            "overdue",
            "unscheduled",
        }
        doc_id = body["id"]
        version = body["version"]

        listed = client.get(
            "/api/v1/documents/controlled-documents?status=all&review_status=all"
        )
        assert listed.status_code == 200
        assert any(row["id"] == doc_id for row in listed.json()["documents"])

        bad_url = client.patch(
            f"/api/v1/documents/controlled-documents/{doc_id}",
            json={
                "version": version,
                "documentNumber": "WI-9",
                "title": "Line Clearance",
                "departmentId": qual.id,
                "documentType": "work_instruction",
                "revision": "A",
                "reviewFrequencyDays": 180,
                "dueNext": "2026-01-01",
                "documentOwner": "Ops Lead",
                "sharepointUrl": "http://insecure.example/x",
                "status": "active",
            },
            headers=HEADERS,
        )
        assert bad_url.status_code == 422
        assert bad_url.json()["detail"]["error"] == "sharepoint_url_invalid"

        archived = client.post(
            f"/api/v1/documents/controlled-documents/{doc_id}/archive",
            json={"version": version, "reason": "Replaced"},
            headers=HEADERS,
        )
        assert archived.status_code == 200
        assert archived.json()["status"] == "archived"

        restored = client.post(
            f"/api/v1/documents/controlled-documents/{doc_id}/restore",
            json={"version": archived.json()["version"]},
            headers=HEADERS,
        )
        assert restored.status_code == 200
        assert restored.json()["status"] == "active"

        setup = client.get("/api/v1/documents/setup")
        assert setup.status_code == 200
        assert setup.json()["documentRegisterReady"] is True

    app.dependency_overrides.clear()
