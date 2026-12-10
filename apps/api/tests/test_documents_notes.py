"""DOCCTRL-065C-A document-level notes on register and import."""

from __future__ import annotations

import base64
import datetime as dt
import io
import sys
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Connection, Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.audit.models import AuditEvent
from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.models import ControlledDocument, Department, DocumentReview
from app.documents.reference import MAX_DOCUMENT_NOTES
from app.documents.register_service import (
    DocumentRuleError,
    create_controlled_document,
    update_controlled_document,
)
from app.documents.schemas import ControlledDocumentCreate, ControlledDocumentUpdate
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
ACTOR_ID = "00000000-0000-4000-8000-000000000073"


def _workbook(rows: list[list[object]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    headers = [
        "Department",
        "Document Number",
        "Revision Number",
        "Document Type",
        "Document Name",
        "Owner",
        "Effective Date",
        "Frequency",
        "Next Review Date",
        "Review Status",
        "Document Status",
        "Notes",
    ]
    for column, header in enumerate(headers, start=1):
        sheet.cell(1, column, header)
    for offset, values in enumerate(rows):
        for column, value in enumerate(values, start=1):
            sheet.cell(2 + offset, column, value)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _row(
    *,
    number: str = "QMS-NOTES-1",
    title: str = "Notes fixture",
    notes: object = "Line one\nLine two",
) -> list[object]:
    return [
        "Quality Management System",
        number,
        "New",
        "SOP",
        title,
        "Pat Owner",
        dt.datetime(2026, 1, 15),
        "Annually",
        dt.datetime(2027, 1, 15),
        "On Track",
        "Active",
        notes,
    ]


def _upload(content: bytes, **extra: object) -> dict[str, object]:
    return {
        "fileName": "notes-fixture.xlsx",
        "fileBase64": base64.b64encode(content).decode("ascii"),
        **extra,
    }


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
    department = db.scalar(select(Department).where(Department.code == "QUAL"))
    assert department is not None
    return department


@requires_postgres
def test_create_edit_empty_and_multiline_notes(db_session: Session) -> None:
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))
    department = _dept(db_session)
    created = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="NOTES-CREATE-1",
            title="Notes create",
            department_id=department.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Owner",
            notes="First line\nSecond line",
        ),
        actor,
    )
    db_session.flush()
    assert created.notes == "First line\nSecond line"

    empty = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="NOTES-CREATE-2",
            title="Notes empty",
            department_id=department.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Owner",
            notes="   ",
        ),
        actor,
    )
    db_session.flush()
    assert empty.notes is None

    updated = update_controlled_document(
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
            due_next=created.due_next,
            document_owner=created.document_owner,
            sharepoint_url=created.sharepoint_url,
            notes="Updated note\nWith lines",
            status=created.status,
        ),
        actor,
    )
    db_session.flush()
    assert updated.notes == "Updated note\nWith lines"

    cleared = update_controlled_document(
        db_session,
        created.id,
        ControlledDocumentUpdate(
            version=updated.version,
            document_number=created.document_number,
            title=created.title,
            department_id=created.department_id,
            document_type=created.document_type,
            revision=created.revision,
            review_frequency_days=created.review_frequency_days,
            due_next=created.due_next,
            document_owner=created.document_owner,
            sharepoint_url=created.sharepoint_url,
            notes=None,
            status=created.status,
        ),
        actor,
    )
    db_session.flush()
    assert cleared.notes is None

    from app.documents.register_service import _normalize_notes

    with pytest.raises(DocumentRuleError) as too_long:
        _normalize_notes("x" * (MAX_DOCUMENT_NOTES + 1))
    assert too_long.value.error == "notes_too_long"


@requires_postgres
def test_notes_audit_logging(db_session: Session) -> None:
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))
    department = _dept(db_session)
    created = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="NOTES-AUDIT-1",
            title="Audit notes",
            department_id=department.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Owner",
            notes="Original",
        ),
        actor,
    )
    db_session.flush()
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
            due_next=created.due_next,
            document_owner=created.document_owner,
            sharepoint_url=created.sharepoint_url,
            notes="Changed",
            status=created.status,
        ),
        actor,
    )
    db_session.flush()
    events = list(
        db_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.entity_type == "documents.controlled_document")
            .where(AuditEvent.entity_key == f"controlled-documents/{created.id}")
            .order_by(AuditEvent.id)
        )
    )
    assert any(event.action == "create" for event in events)
    updates = [event for event in events if event.action == "update"]
    assert updates
    assert updates[-1].new_value["notes"] == "Changed"
    assert updates[-1].old_value["notes"] == "Original"


@requires_postgres
def test_import_preserves_and_updates_notes(app: FastAPI, db_session: Session) -> None:
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_IMPORT)
    client = TestClient(app)
    content = _workbook([_row(number="QMS-NOTES-10", notes="Imported\nmultiline")])
    preview = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(content),
        headers=HEADERS,
    )
    assert preview.status_code == 200, preview.text
    row = preview.json()["rows"][0]
    assert row["notes"] == "Imported\nmultiline"
    assert row["importReady"] is True
    approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(content, approvedExcelRows=[row["excelRow"]]),
        headers=HEADERS,
    )
    assert approval.status_code == 200, approval.text
    execute = client.post(
        f"/api/v1/documents/imports/approvals/{approval.json()['approvalId']}/execute",
        json=_upload(content, confirm=True),
        headers=HEADERS,
    )
    assert execute.status_code == 200, execute.text
    document = db_session.scalar(
        select(ControlledDocument).where(ControlledDocument.document_number == "QMS-NOTES-10")
    )
    assert document is not None
    assert document.notes == "Imported\nmultiline"

    # Reimport without approving updates leaves notes alone.
    changed = _workbook(
        [_row(number="QMS-NOTES-10", title="Notes fixture", notes="Should not apply")]
    )
    preview2 = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(changed),
        headers=HEADERS,
    )
    assert preview2.status_code == 200
    update_row = preview2.json()["rows"][0]
    assert update_row["disposition"] == "potential_update"
    assert update_row["notesChanged"] is True
    assert update_row["matchedDocumentNotes"] == "Imported\nmultiline"

    # Rejected update: approve nothing for updates (create-only empty) — approve other unused.
    # Explicitly do not approve this update.
    db_session.refresh(document)
    assert document.notes == "Imported\nmultiline"

    # Approved note update.
    approval2 = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(changed, approvedExcelRows=[update_row["excelRow"]]),
        headers=HEADERS,
    )
    assert approval2.status_code == 200, approval2.text
    execute2 = client.post(
        f"/api/v1/documents/imports/approvals/{approval2.json()['approvalId']}/execute",
        json=_upload(changed, confirm=True),
        headers=HEADERS,
    )
    assert execute2.status_code == 200, execute2.text
    db_session.refresh(document)
    assert document.notes == "Should not apply"

    # Empty workbook notes preserve existing notes on approved update of other fields.
    empty_notes = _workbook([_row(number="QMS-NOTES-10", title="Notes fixture", notes=None)])
    # Change revision so update is meaningful; notes cell empty.
    empty_notes = _workbook(
        [
            [
                "Quality Management System",
                "QMS-NOTES-10",
                "2",
                "SOP",
                "Notes fixture",
                "Pat Owner",
                dt.datetime(2026, 1, 15),
                "Annually",
                dt.datetime(2027, 1, 15),
                "On Track",
                "Active",
                None,
            ]
        ]
    )
    preview3 = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(empty_notes),
        headers=HEADERS,
    )
    update_row3 = preview3.json()["rows"][0]
    assert update_row3["notes"] is None
    assert update_row3["notesChanged"] is False
    approval3 = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(empty_notes, approvedExcelRows=[update_row3["excelRow"]]),
        headers=HEADERS,
    )
    execute3 = client.post(
        f"/api/v1/documents/imports/approvals/{approval3.json()['approvalId']}/execute",
        json=_upload(empty_notes, confirm=True),
        headers=HEADERS,
    )
    assert execute3.status_code == 200, execute3.text
    db_session.refresh(document)
    assert document.revision == "2"
    assert document.notes == "Should not apply"


@requires_postgres
def test_import_notes_do_not_touch_review_history(app: FastAPI, db_session: Session) -> None:
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))
    department = _dept(db_session)
    created = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="QMS-NOTES-20",
            title="Review intact",
            department_id=department.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Owner",
            due_next=dt.date(2027, 1, 15),
            notes="Before",
        ),
        actor,
    )
    review = DocumentReview(
        document_id=created.id,
        status="scheduled",
        assigned_reviewer_user_id=ACTOR_ID,
        due_date=dt.date(2027, 1, 15),
        frequency_days_snapshot=365,
        frequency_unit_snapshot="days",
        additional_notes="Review-cycle finding",
        version=1,
        created_at=dt.datetime.now(dt.UTC),
        created_by=ACTOR_ID,
        updated_at=dt.datetime.now(dt.UTC),
        updated_by=ACTOR_ID,
    )
    db_session.add(review)
    db_session.flush()
    review_id = review.id

    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_IMPORT)
    client = TestClient(app)
    content = _workbook(
        [_row(number="QMS-NOTES-20", title="Review intact", notes="After import")]
    )
    preview = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(content),
        headers=HEADERS,
    )
    row = preview.json()["rows"][0]
    approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(content, approvedExcelRows=[row["excelRow"]]),
        headers=HEADERS,
    )
    execute = client.post(
        f"/api/v1/documents/imports/approvals/{approval.json()['approvalId']}/execute",
        json=_upload(content, confirm=True),
        headers=HEADERS,
    )
    assert execute.status_code == 200, execute.text
    remaining = db_session.get(DocumentReview, review_id)
    assert remaining is not None
    assert remaining.additional_notes == "Review-cycle finding"
    document = db_session.get(ControlledDocument, created.id)
    assert document is not None
    assert document.notes == "After import"


@requires_postgres
def test_migration_0031_notes_column_exists(db_session: Session) -> None:
    from sqlalchemy import text

    exists = db_session.execute(
        text(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'documents'
              AND table_name = 'controlled_documents'
              AND column_name = 'notes'
            """
        )
    ).scalar()
    assert exists == 1


def test_import_preview_preserves_multiline_notes_without_db() -> None:
    from app.documents.import_preview import (
        CatalogClassification,
        CatalogDepartment,
        preview_workbook,
    )

    content = _workbook([_row(notes="Alpha\nBeta\nGamma")])
    preview = preview_workbook(
        content,
        departments=[CatalogDepartment(1, "QUAL", "Quality", True)],
        classifications=[CatalogClassification(1, "QMS", "QMS", True)],
        register=[],
    )
    assert preview.rows[0].notes == "Alpha\nBeta\nGamma"
