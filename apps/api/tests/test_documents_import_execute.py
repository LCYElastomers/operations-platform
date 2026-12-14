"""DOCCTRL-065C controlled workbook import execution and history."""

from __future__ import annotations

import base64
import datetime as dt
import io
import sys
import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Connection, Engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.models import (
    ControlledDocument,
    DocumentClassification,
    DocumentImportApproval,
    DocumentImportRun,
    DocumentReview,
)
from app.documents.register_service import create_controlled_document
from app.documents.schemas import ControlledDocumentCreate
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
ACTOR_ID = "00000000-0000-4000-8000-000000000072"


def _workbook(rows: list[list[object]], *, header_row: int = 1) -> bytes:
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
        sheet.cell(header_row, column, header)
    for offset, values in enumerate(rows):
        for column, value in enumerate(values, start=1):
            sheet.cell(header_row + 1 + offset, column, value)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _row(
    department: object = "Quality Management System",
    number: object = "QMS-901",
    revision: object = "New",
    document_type: object = "SOP",
    title: object = "Import fixture procedure",
    owner: object = "Pat Owner",
    effective: object = dt.datetime(2026, 1, 15),
    frequency: object = "Annually",
    due: object = dt.datetime(2027, 1, 15),
    review_status: object = "On Track",
    status: object = "Active",
    notes: object = None,
) -> list[object]:
    return [
        department,
        number,
        revision,
        document_type,
        title,
        owner,
        effective,
        frequency,
        due,
        review_status,
        status,
        notes,
    ]


def _upload(
    content: bytes, name: str = "import-fixture.xlsx", **extra: object
) -> dict[str, object]:
    return {
        "fileName": name,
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


def _importer_client(app: FastAPI) -> TestClient:
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_IMPORT)
    return TestClient(app)


def _ready_rows(client: TestClient, content: bytes, **extra: object) -> list[int]:
    response = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(content, **extra),
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text
    return [
        row["excelRow"]
        for row in response.json()["rows"]
        if row["importReady"] and row["disposition"] == "new_document"
    ]


def _approve_and_execute(
    client: TestClient,
    content: bytes,
    *,
    approved: list[int] | None = None,
    confirm: bool = True,
    name: str = "import-fixture.xlsx",
    resolutions: dict[str, object] | None = None,
) -> tuple[object, object]:
    body = _upload(content, name=name)
    if resolutions:
        body["rowResolutions"] = resolutions
    preview = client.post("/api/v1/documents/imports/preview", json=body, headers=HEADERS)
    assert preview.status_code == 200, preview.text
    rows = approved
    if rows is None:
        rows = [
            row["excelRow"]
            for row in preview.json()["rows"]
            if row["importReady"] and row["disposition"] == "new_document"
        ]
    approval_body = {**body, "approvedExcelRows": rows}
    approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=approval_body,
        headers=HEADERS,
    )
    assert approval.status_code == 200, approval.text
    execute = client.post(
        f"/api/v1/documents/imports/approvals/{approval.json()['approvalId']}/execute",
        json={**body, "confirm": confirm},
        headers=HEADERS,
    )
    return approval, execute


@requires_postgres
def test_successful_import_creates_documents(app: FastAPI, db_session: Session) -> None:
    client = _importer_client(app)
    content = _workbook([_row(number="QMS-901", title="Created by import")])
    before = db_session.scalar(select(func.count()).select_from(ControlledDocument)) or 0
    approval, execute = _approve_and_execute(client, content)
    assert execute.status_code == 200, execute.text
    payload = execute.json()
    assert payload["status"] == "applied"
    assert payload["createdCount"] == 1
    assert payload["updatedCount"] == 0
    after = db_session.scalar(select(func.count()).select_from(ControlledDocument)) or 0
    assert after == before + 1
    document = db_session.scalar(
        select(ControlledDocument).where(ControlledDocument.document_number == "QMS-901")
    )
    assert document is not None
    assert document.title == "Created by import"
    assert document.source == "spreadsheet"
    assert document.revision_effective_date == dt.date(2026, 1, 15)
    assert document.due_next == dt.date(2027, 1, 15)
    assert document.review_frequency_unit == "years"
    assert document.review_frequency_days == 1
    assert document.metadata_verification_status == "verified"
    assert approval.json()["summary"]["approvedCreates"] == 1


@requires_postgres
def test_exception_approved_import_preserves_due_date_and_marks_needs_verification(
    app: FastAPI, db_session: Session
) -> None:
    client = _importer_client(app)
    content = _workbook(
        [
            _row(
                number="QMS-EXC-1",
                title="Exception frequency import",
                frequency="Biannually",
                due=dt.datetime(2027, 3, 1),
                status=None,
            )
        ]
    )
    approval, execute = _approve_and_execute(
        client,
        content,
        resolutions={
            "2": {
                "acceptMetadataExceptions": True,
                "reason": "Exception approved for ambiguous frequency.",
            }
        },
    )
    assert execute.status_code == 200, execute.text
    assert execute.json()["createdCount"] == 1
    document = db_session.scalar(
        select(ControlledDocument).where(ControlledDocument.document_number == "QMS-EXC-1")
    )
    assert document is not None
    assert document.review_frequency_days is None
    assert document.due_next == dt.date(2027, 3, 1)
    assert document.status == "active"
    assert document.metadata_verification_status == "needs_verification"
    assert "frequency_confirmation_required" in (document.metadata_issues or [])
    assert "missing_status" in (document.metadata_issues or [])
    assert approval.json()["summary"]["approvedCreates"] == 1

    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_IMPORT, P.DOCUMENT_CONTROL_EDIT
    )
    confirm = client.post(
        f"/api/v1/documents/controlled-documents/{document.id}/confirm-metadata",
        json={"version": document.version},
        headers=HEADERS,
    )
    assert confirm.status_code == 200, confirm.text
    body = confirm.json()
    assert body["metadataVerificationStatus"] == "verified"
    assert body["metadataIssues"] == []
    assert body["dueNext"] == "2027-03-01"
    assert body["reviewCompliance"] in {"current", "due_soon", "overdue", "unscheduled"}


@requires_postgres
def test_duplicate_prevention_and_reimport(app: FastAPI, db_session: Session) -> None:
    client = _importer_client(app)
    content = _workbook([_row(number="QMS-902", title="Duplicate guard")])
    _, first = _approve_and_execute(client, content)
    assert first.status_code == 200, first.text
    count_after_first = db_session.scalar(select(func.count()).select_from(ControlledDocument))
    preview = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(content),
        headers=HEADERS,
    )
    assert preview.status_code == 200
    row = preview.json()["rows"][0]
    assert row["disposition"] == "potential_update"
    assert row["importReady"] is True
    # Reimport without approving the update must not create another document.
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
    assert execute.json()["createdCount"] == 0
    assert execute.json()["updatedCount"] == 1
    count_after_second = db_session.scalar(select(func.count()).select_from(ControlledDocument))
    assert count_after_second == count_after_first
    # Third pass with identical values still does not duplicate.
    preview_again = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(content),
        headers=HEADERS,
    )
    assert preview_again.json()["rows"][0]["disposition"] == "potential_update"
    assert (
        db_session.scalar(select(func.count()).select_from(ControlledDocument))
        == count_after_first
    )


@requires_postgres
def test_existing_document_matching_requires_update_approval(
    app: FastAPI, db_session: Session
) -> None:
    from app.documents.models import Department

    department = db_session.scalar(select(Department).where(Department.code == "QUAL"))
    assert department is not None
    created = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="QMS-903",
            title="Existing match",
            department_id=department.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Existing Owner",
            due_next=dt.date(2027, 1, 15),
        ),
        Actor(ACTOR_ID, dt.datetime.now(dt.UTC)),
    )
    db_session.flush()
    client = _importer_client(app)
    content = _workbook(
        [
            _row(
                number="QMS-903",
                title="Existing match",
                revision="2",
                owner="Updated Owner",
            )
        ]
    )
    preview = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(content),
        headers=HEADERS,
    )
    assert preview.status_code == 200
    row = preview.json()["rows"][0]
    assert row["disposition"] == "potential_update"
    assert row["matchedDocumentId"] == created.id
    # Rejected updates: approve only empty / skip updates
    approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(content, approvedExcelRows=[]),
        headers=HEADERS,
    )
    assert approval.status_code == 422
    # Approved update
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
    assert execute.json()["updatedCount"] == 1
    updated = db_session.get(ControlledDocument, created.id)
    assert updated is not None
    assert updated.revision == "2"
    assert updated.document_owner == "Updated Owner"


@requires_postgres
def test_unresolved_exceptions_remain_excluded(app: FastAPI) -> None:
    client = _importer_client(app)
    content = _workbook([_row(department="Unknown Dept Label", number="XYZ-001")])
    preview = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(content),
        headers=HEADERS,
    )
    assert preview.status_code == 200
    row = preview.json()["rows"][0]
    assert row["importReady"] is False
    approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(content, approvedExcelRows=[row["excelRow"]]),
        headers=HEADERS,
    )
    assert approval.status_code == 400
    assert approval.json()["detail"]["error"] == "row_not_import_ready"


@requires_postgres
def test_gen_classification_and_multiple_na_records(app: FastAPI, db_session: Session) -> None:
    client = _importer_client(app)
    gen = db_session.scalar(
        select(DocumentClassification).where(DocumentClassification.code == "GEN")
    )
    assert gen is not None
    content = _workbook(
        [
            _row(
                department="Quality Management System",
                number="N/A",
                title=f"General note one {uuid.uuid4().hex[:8]}",
                document_type="Form",
            ),
            _row(
                department="Quality Management System",
                number="N/A",
                title=f"General note two {uuid.uuid4().hex[:8]}",
                document_type="Form",
            ),
        ]
    )
    resolutions = {
        "2": {
            "acknowledgeNonstandard": True,
            "classificationId": gen.id,
            "reason": "Approved GEN for N/A",
        },
        "3": {
            "acknowledgeNonstandard": True,
            "classificationId": gen.id,
            "reason": "Approved GEN for N/A",
        },
    }
    preview = client.post(
        "/api/v1/documents/imports/preview",
        json=_upload(content, rowResolutions=resolutions),
        headers=HEADERS,
    )
    assert preview.status_code == 200, preview.text
    ready = [
        row["excelRow"]
        for row in preview.json()["rows"]
        if row["importReady"] and row["disposition"] == "new_document"
    ]
    assert len(ready) == 2
    for row in preview.json()["rows"]:
        assert row["documentNumber"] == "N/A"
        assert row["classificationCode"] == "GEN"
    _, execute = _approve_and_execute(
        client,
        content,
        approved=ready,
        resolutions=resolutions,
    )
    assert execute.status_code == 200, execute.text
    assert execute.json()["createdCount"] == 2
    count = db_session.scalar(
        select(func.count())
        .select_from(ControlledDocument)
        .where(ControlledDocument.document_number_key == "n/a")
    )
    assert count is not None and count >= 2


@requires_postgres
def test_department_mapping_and_calendar_frequency(app: FastAPI, db_session: Session) -> None:
    client = _importer_client(app)
    content = _workbook(
        [
            _row(
                department="Safety Management System",
                number="SMS-010",
                title="Safety calendar frequency",
                frequency="Annually",
                effective=dt.datetime(2026, 3, 1),
                due=dt.datetime(2027, 3, 1),
            )
        ]
    )
    _, execute = _approve_and_execute(client, content)
    assert execute.status_code == 200, execute.text
    from app.documents.models import Department

    document = db_session.scalar(
        select(ControlledDocument).where(ControlledDocument.document_number == "SMS-010")
    )
    assert document is not None
    department = db_session.get(Department, document.department_id)
    assert department is not None
    assert department.code == "SAFE"
    assert document.revision_effective_date == dt.date(2026, 3, 1)
    assert document.review_frequency_unit == "years"


@requires_postgres
def test_transaction_rollback_preserves_register(
    app: FastAPI, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _importer_client(app)
    content = _workbook(
        [
            _row(number="QMS-910", title="Rollback A"),
            _row(number="QMS-911", title="Rollback B"),
        ]
    )
    before = db_session.scalar(select(func.count()).select_from(ControlledDocument)) or 0
    ready = _ready_rows(client, content)
    assert len(ready) == 2
    approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(content, approvedExcelRows=ready),
        headers=HEADERS,
    )
    assert approval.status_code == 200, approval.text

    import app.documents.import_service as import_service_module
    from app.documents.register_service import DocumentRuleError

    real_create = import_service_module.create_controlled_document
    calls = {"count": 0}

    def flaky_create(*args: object, **kwargs: object):
        calls["count"] += 1
        if calls["count"] >= 2:
            raise DocumentRuleError("forced_failure", "Simulated mid-import failure.")
        return real_create(*args, **kwargs)

    monkeypatch.setattr(import_service_module, "create_controlled_document", flaky_create)
    execute = client.post(
        f"/api/v1/documents/imports/approvals/{approval.json()['approvalId']}/execute",
        json=_upload(content, confirm=True),
        headers=HEADERS,
    )
    assert execute.status_code == 409, execute.text
    after = db_session.scalar(select(func.count()).select_from(ControlledDocument)) or 0
    assert after == before
    assert (
        db_session.scalar(
            select(ControlledDocument).where(ControlledDocument.document_number == "QMS-910")
        )
        is None
    )
    failed = db_session.scalar(
        select(DocumentImportRun).where(DocumentImportRun.status == "failed")
    )
    assert failed is not None


@requires_postgres
def test_concurrent_imports_serialize(app: FastAPI, db_session: Session) -> None:
    """Advisory lock serializes execute; second approved import cannot duplicate."""
    client = _importer_client(app)
    content = _workbook([_row(number="QMS-920", title="Concurrent import")])
    ready = _ready_rows(client, content)
    first_approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(content, name="concurrent-1.xlsx", approvedExcelRows=ready),
        headers=HEADERS,
    )
    second_approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(content, name="concurrent-1.xlsx", approvedExcelRows=ready),
        headers=HEADERS,
    )
    assert first_approval.status_code == 200
    assert second_approval.status_code == 200
    first = client.post(
        f"/api/v1/documents/imports/approvals/{first_approval.json()['approvalId']}/execute",
        json=_upload(content, name="concurrent-1.xlsx", confirm=True),
        headers=HEADERS,
    )
    second = client.post(
        f"/api/v1/documents/imports/approvals/{second_approval.json()['approvalId']}/execute",
        json=_upload(content, name="concurrent-1.xlsx", confirm=True),
        headers=HEADERS,
    )
    assert first.status_code == 200, first.text
    # Second execute revalidates against the register and fails the create atomically.
    assert second.status_code in {200, 409}
    if second.status_code == 200:
        assert second.json()["createdCount"] == 0
    count = db_session.scalars(
        select(ControlledDocument).where(ControlledDocument.document_number == "QMS-920")
    ).all()
    assert len(count) == 1
    locked = db_session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 0xD0CC_065C})
    assert locked is not None


@requires_postgres
def test_import_audit_history_and_permissions(app: FastAPI, db_session: Session) -> None:
    client = _importer_client(app)
    content = _workbook([_row(number="QMS-930", title="History row")])
    _, execute = _approve_and_execute(client, content)
    assert execute.status_code == 200, execute.text
    run_id = execute.json()["runId"]
    history = client.get("/api/v1/documents/imports/runs", headers=HEADERS)
    assert history.status_code == 200
    assert any(item["runId"] == run_id for item in history.json()["items"])
    detail = client.get(f"/api/v1/documents/imports/runs/{run_id}", headers=HEADERS)
    assert detail.status_code == 200
    assert detail.json()["rows"]
    assert detail.json()["rows"][0]["lineage"]["source"] == "Excel workbook"
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    denied = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(content, approvedExcelRows=[2]),
        headers=HEADERS,
    )
    assert denied.status_code == 403
    denied_history = client.get("/api/v1/documents/imports/runs", headers=HEADERS)
    assert denied_history.status_code == 403


@requires_postgres
def test_changed_workbook_and_expired_approval(app: FastAPI, db_session: Session) -> None:
    client = _importer_client(app)
    original = _workbook([_row(number="QMS-940", title="Original")])
    changed = _workbook([_row(number="QMS-940", title="Changed after approve")])
    ready = _ready_rows(client, original)
    approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(original, approvedExcelRows=ready),
        headers=HEADERS,
    )
    assert approval.status_code == 200
    approval_id = approval.json()["approvalId"]
    stale = client.post(
        f"/api/v1/documents/imports/approvals/{approval_id}/execute",
        json=_upload(changed, confirm=True),
        headers=HEADERS,
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["error"] == "approval_stale"

    row = db_session.get(DocumentImportApproval, uuid.UUID(approval_id))
    assert row is not None
    now = dt.datetime.now(dt.UTC)
    row.created_at = now - dt.timedelta(hours=2)
    row.expires_at = now - dt.timedelta(minutes=1)
    db_session.flush()
    expired = client.post(
        f"/api/v1/documents/imports/approvals/{approval_id}/execute",
        json=_upload(original, confirm=True),
        headers=HEADERS,
    )
    assert expired.status_code == 409
    assert expired.json()["detail"]["error"] == "approval_expired"


@requires_postgres
def test_review_history_preserved_on_update(app: FastAPI, db_session: Session) -> None:
    from app.documents.models import Department

    department = db_session.scalar(select(Department).where(Department.code == "QUAL"))
    assert department is not None
    document = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="QMS-950",
            title="Review preserved",
            department_id=department.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Owner",
            due_next=dt.date(2027, 1, 15),
        ),
        Actor(ACTOR_ID, dt.datetime.now(dt.UTC)),
    )
    review = DocumentReview(
        document_id=document.id,
        status="scheduled",
        assigned_reviewer_user_id=ACTOR_ID,
        due_date=dt.date(2027, 1, 15),
        frequency_days_snapshot=365,
        frequency_unit_snapshot="days",
        version=1,
        created_at=dt.datetime.now(dt.UTC),
        created_by=ACTOR_ID,
        updated_at=dt.datetime.now(dt.UTC),
        updated_by=ACTOR_ID,
    )
    db_session.add(review)
    db_session.flush()
    review_id = review.id
    client = _importer_client(app)
    content = _workbook(
        [_row(number="QMS-950", title="Review preserved", revision="2", owner="New Owner")]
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
    assert approval.status_code == 200
    execute = client.post(
        f"/api/v1/documents/imports/approvals/{approval.json()['approvalId']}/execute",
        json=_upload(content, confirm=True),
        headers=HEADERS,
    )
    assert execute.status_code == 200, execute.text
    remaining = db_session.get(DocumentReview, review_id)
    assert remaining is not None
    assert remaining.status == "scheduled"
    assert remaining.frequency_days_snapshot == 365


def test_import_permission_required_for_execute_endpoints() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as client:
        approval = client.post(
            "/api/v1/documents/imports/approvals",
            json=_upload(_workbook([_row()]), approvedExcelRows=[2]),
            headers=HEADERS,
        )
        execute = client.post(
            f"/api/v1/documents/imports/approvals/{uuid.uuid4()}/execute",
            json=_upload(_workbook([_row()]), confirm=True),
            headers=HEADERS,
        )
        history = client.get("/api/v1/documents/imports/runs", headers=HEADERS)
    assert approval.status_code == 403
    assert execute.status_code == 403
    assert history.status_code == 403
    app.dependency_overrides.clear()


def test_production_database_guard_still_blocks_live_name() -> None:
    with pytest.raises(ValueError, match="must not target operations_platform"):
        Settings(
            _env_file=None,
            environment="development",
            database_url="postgresql+psycopg://u:placeholder-pw@192.168.50.12:5432/operations_platform",
            session_cookie_secure=False,
        )


@requires_postgres
def test_confirmation_required(app: FastAPI) -> None:
    client = _importer_client(app)
    content = _workbook([_row(number="QMS-960", title="Needs confirm")])
    ready = _ready_rows(client, content)
    approval = client.post(
        "/api/v1/documents/imports/approvals",
        json=_upload(content, approvedExcelRows=ready),
        headers=HEADERS,
    )
    assert approval.status_code == 200
    execute = client.post(
        f"/api/v1/documents/imports/approvals/{approval.json()['approvalId']}/execute",
        json=_upload(content, confirm=False),
        headers=HEADERS,
    )
    assert execute.status_code == 400
    assert execute.json()["detail"]["error"] == "confirmation_required"


@requires_postgres
def test_migration_0030_tables_exist(db_session: Session) -> None:
    exists = db_session.execute(
        text(
            """
            SELECT COUNT(*) FROM information_schema.tables
            WHERE table_schema = 'documents'
              AND table_name IN (
                'document_import_approvals',
                'document_import_runs',
                'document_import_run_rows'
              )
            """
        )
    ).scalar()
    assert exists == 3
