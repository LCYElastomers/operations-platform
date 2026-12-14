"""DOCCTRL-090: nullable revision, OperatorHub RO source gate, connector preview."""

from __future__ import annotations

import datetime as dt
import io
import uuid
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from postgres_support import requires_postgres
from sqlalchemy import Engine, func, insert, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.engine import Connection

from app.auth.models import User, UserRole
from app.documents import operatorhub_import, register_service
from app.documents.models import ControlledDocument, Department, DocumentImportRun
from app.documents.operatorhub_source import (
    OperatorHubSopRow,
    OperatorHubSourceError,
    assert_read_only_session,
    assert_source_identity,
    source_id_for_uuid,
)
from app.documents.reference import REVISION_NOT_VERIFIED_LABEL, format_revision_display
from app.documents.review_service import (
    create_review,
    prepare_signoff,
    sign_off,
    start_review,
)
from app.documents.schemas import (
    ControlledDocumentCreate,
    DocumentReviewCreate,
    DocumentReviewSignOff,
    DocumentReviewVersioned,
    OperatorHubRowResolution,
)
from app.documents.service import Actor

MIGRATION_0034 = next(
    (Path(__file__).parents[1] / "alembic" / "versions").glob(
        "*-0034_document_control_nullable_revision.py"
    )
)
ACTOR_ID = "00000000-0000-4000-8000-000000000090"
REVIEWER = "00000000-0000-4000-8000-000000000091"


def test_nullable_revision_migration_is_additive() -> None:
    source = MIGRATION_0034.read_text(encoding="utf-8")
    assert 'revision: str = "0034"' in source
    assert 'down_revision: str | Sequence[str] | None = "0033"' in source
    assert "nullable=True" in source
    assert "revision IS NULL OR" in source


def test_format_revision_display_not_verified() -> None:
    assert format_revision_display(None) == REVISION_NOT_VERIFIED_LABEL
    assert format_revision_display("") == REVISION_NOT_VERIFIED_LABEL
    assert format_revision_display("  ") == REVISION_NOT_VERIFIED_LABEL
    assert format_revision_display("A") == "A"


def test_source_identity_refuses_writable_app_role() -> None:
    with pytest.raises(OperatorHubSourceError) as err:
        assert_source_identity(
            "postgresql+psycopg://operator_exam_app:x@192.168.50.12:5432/operator_exam"
        )
    assert err.value.error == "operatorhub_writable_role_refused"


def test_source_identity_refuses_operations_platform_db() -> None:
    with pytest.raises(OperatorHubSourceError) as err:
        assert_source_identity(
            "postgresql+psycopg://operations_platform_oh_readonly:x@"
            "192.168.50.12:5432/operations_platform"
        )
    assert err.value.error == "operatorhub_source_refused"


def test_source_identity_requires_oh_readonly_user() -> None:
    with pytest.raises(OperatorHubSourceError) as err:
        assert_source_identity(
            "postgresql+psycopg://some_other_ro:x@192.168.50.12:5432/operator_exam"
        )
    assert err.value.error == "operatorhub_source_user_refused"


def test_source_identity_accepts_oh_readonly_on_operator_exam() -> None:
    parsed = assert_source_identity(
        "postgresql+psycopg://operations_platform_oh_readonly:x@"
        "192.168.50.12:5432/operator_exam"
    )
    assert parsed.database == "operator_exam"
    assert parsed.username == "operations_platform_oh_readonly"


def test_destination_dev_allows_dev_database() -> None:
    operatorhub_import.assert_destination_allows_operatorhub_import(
        live_database="operations_platform_dev",
        configured_database="operations_platform_dev",
        environment="development",
    )


def test_destination_dev_refuses_production_database() -> None:
    with pytest.raises(operatorhub_import.OperatorHubImportError) as err:
        operatorhub_import.assert_destination_allows_operatorhub_import(
            live_database="operations_platform",
            configured_database="operations_platform",
            environment="development",
        )
    assert err.value.error == "destination_refused"
    assert "operations_platform_dev" in err.value.message


def test_destination_dev_refuses_configured_production_url() -> None:
    with pytest.raises(operatorhub_import.OperatorHubImportError) as err:
        operatorhub_import.assert_destination_allows_operatorhub_import(
            live_database="operations_platform_dev",
            configured_database="operations_platform",
            environment="development",
        )
    assert err.value.error == "destination_refused"


def test_destination_production_allows_operations_platform() -> None:
    operatorhub_import.assert_destination_allows_operatorhub_import(
        live_database="operations_platform",
        configured_database="operations_platform",
        environment="production",
    )


def test_destination_production_refuses_dev_database() -> None:
    with pytest.raises(operatorhub_import.OperatorHubImportError) as err:
        operatorhub_import.assert_destination_allows_operatorhub_import(
            live_database="operations_platform_dev",
            configured_database="operations_platform_dev",
            environment="production",
        )
    assert err.value.error == "destination_refused"
    assert "operations_platform" in err.value.message


def test_production_execute_still_requires_confirm() -> None:
    """Production destination allowance never bypasses explicit confirmation."""
    with pytest.raises(operatorhub_import.OperatorHubImportError) as err:
        operatorhub_import.execute_import(
            MagicMock(),
            uuid.uuid4(),
            confirm=False,
            approved_source_ids=["operatorhub:x"],
            actor=Actor(ACTOR_ID, dt.datetime.now(dt.UTC)),
        )
    assert err.value.error == "confirmation_required"


def test_assert_read_only_session_denies_write_privileges() -> None:
    connection = MagicMock()

    def _execute(statement, params=None):  # noqa: ANN001
        sql = str(statement)
        result = MagicMock()
        if "current_user" in sql and "current_database" in sql:
            result.one.return_value = ("operations_platform_oh_readonly", "operator_exam")
            return result
        if "has_table_privilege" in sql:
            priv = (params or {}).get("priv")
            # SELECT ok, write privileges present → refuse
            result.scalar.return_value = True if priv != "SELECT" else True
            if priv == "SELECT":
                result.scalar.return_value = True
            else:
                result.scalar.return_value = True
            return result
        result.scalars.return_value = ["SELECT"]
        return result

    connection.execute.side_effect = _execute
    with pytest.raises(OperatorHubSourceError) as err:
        assert_read_only_session(connection)
    assert err.value.error == "operatorhub_write_privilege_detected"


def test_execute_requires_confirm() -> None:
    with pytest.raises(operatorhub_import.OperatorHubImportError) as err:
        operatorhub_import.execute_import(
            MagicMock(),
            uuid.uuid4(),
            confirm=False,
            approved_source_ids=["operatorhub:x"],
            actor=Actor(ACTOR_ID, dt.datetime.now(dt.UTC)),
        )
    assert err.value.error == "confirmation_required"


def test_operatorhub_execute_requires_import_permission() -> None:
    """Server-side authorization: viewers cannot execute OperatorHub imports."""
    from fastapi.testclient import TestClient

    from app.core.authorization import get_user_principal
    from app.core.config import Settings, get_settings
    from app.core.permissions import Permission
    from app.main import create_app
    from principals import as_user

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, environment="test", session_cookie_secure=False
    )
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        Permission.DOCUMENT_CONTROL_VIEW
    )
    client = TestClient(app)
    response = client.post(
        f"/api/v1/documents/imports/operatorhub/approvals/{uuid.uuid4()}/execute",
        json={
            "confirm": True,
            "approvedSourceIds": ["operatorhub:x"],
            "rowResolutions": {},
        },
        headers={"X-Requested-With": "operations-platform"},
    )
    assert response.status_code == 403


def _sop(
    *,
    sop_id: str | None = None,
    number: str = "SOP 900.1.1",
    title: str = "Test SOP",
    revision: str | None = None,
    frequency: int | None = 365,
    due_next: dt.date | None = dt.date(2027, 1, 1),
    url: str | None = "https://contoso.sharepoint.com/sites/docs/sop",
    archived: bool = False,
    active: bool = True,
    areas: tuple[str, ...] = ("300",),
) -> OperatorHubSopRow:
    return OperatorHubSopRow(
        id=sop_id or str(uuid.uuid4()),
        number=number,
        title=title,
        revision=revision,
        review_frequency_days=frequency,
        due_next=due_next,
        sharepoint_url=url,
        is_active=active,
        is_archived=archived,
        plant_area_codes=areas,
        imported_area=None,
        job_position=None,
    )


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


def _actor() -> Actor:
    return Actor(ACTOR_ID, dt.datetime.now(dt.UTC))


def _prod(db: Session) -> Department:
    dept = db.scalar(select(Department).where(Department.code == "PROD"))
    assert dept is not None
    return dept


def _ensure_reviewer(db: Session) -> uuid.UUID:
    user_uuid = uuid.UUID(REVIEWER)
    existing = db.get(User, user_uuid)
    now = dt.datetime.now(dt.UTC)
    if existing is None:
        db.add(
            User(
                id=user_uuid,
                email="oh-reviewer@example.com",
                name="OH Reviewer",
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
    return user_uuid


@requires_postgres
def test_nullable_revision_create_and_display(db_session: Session) -> None:
    prod = _prod(db_session)
    created = register_service.create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"SOP-OH-NULL-{uuid.uuid4().hex[:8]}",
            title="Nullable revision fixture",
            department_id=prod.id,
            document_type="sop",
            revision=None,
            review_frequency_days=365,
            document_owner="Production",
            status="active",
            source="manual",
        ),
        _actor(),
    )
    assert created.revision is None
    assert created.revision_label == REVISION_NOT_VERIFIED_LABEL


@requires_postgres
def test_sign_off_requires_revision_and_does_not_update_master(db_session: Session) -> None:
    prod = _prod(db_session)
    _ensure_reviewer(db_session)
    doc = register_service.create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"SOP-OH-SO-{uuid.uuid4().hex[:8]}",
            title="Sign-off revision fixture",
            department_id=prod.id,
            document_type="sop",
            revision=None,
            review_frequency_days=365,
            due_next=dt.date(2027, 6, 1),
            document_owner="Production",
            status="active",
            source="manual",
        ),
        _actor(),
    )
    reviewer = Actor(REVIEWER, dt.datetime.now(dt.UTC))
    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        _actor(),
    )
    started = start_review(
        db_session, review.id, DocumentReviewVersioned(version=review.version), reviewer
    )
    ready = prepare_signoff(
        db_session, review.id, DocumentReviewVersioned(version=started.version), reviewer
    )
    completed = sign_off(
        db_session,
        review.id,
        DocumentReviewSignOff(
            version=ready.version,
            revision="Rev-Verified-1",
            revision_acknowledged=True,
        ),
        reviewer,
    )
    assert completed.revision_verified is True
    assert completed.revision_at_sign_off == "Rev-Verified-1"
    assert completed.document_revision is None
    assert completed.document_revision_label == REVISION_NOT_VERIFIED_LABEL

    row = db_session.execute(
        text("SELECT revision FROM documents.controlled_documents WHERE id = :id"),
        {"id": doc.id},
    ).one()
    assert row.revision is None


@requires_postgres
def test_operatorhub_preview_duplicate_and_null_revision(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    prod = _prod(db_session)
    sop_id = str(uuid.uuid4())
    number = f"SOP OH-{uuid.uuid4().hex[:6]}"
    register_service.create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=number,
            title="Existing OH conflict",
            department_id=prod.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Production",
            status="active",
            source="spreadsheet",
            source_id="spreadsheet:fixture",
        ),
        _actor(),
    )

    monkeypatch.setattr(
        operatorhub_import,
        "extract_sops",
        lambda url=None: [
            _sop(sop_id=sop_id, number=number, title="Conflict title", revision=None),
            _sop(
                number=f"SOP OH-NEW-{uuid.uuid4().hex[:6]}",
                title="Ready SOP",
                revision=None,
            ),
        ],
    )
    preview = operatorhub_import.preview_operatorhub(db_session)
    assert preview.extracted_count == 2
    conflict = next(row for row in preview.rows if row.document_number == number)
    assert "document_number_conflict" in conflict.exception_types
    assert conflict.import_ready is False
    ready = next(row for row in preview.rows if row.disposition == "new_document")
    assert ready.revision is None
    assert ready.import_ready is True
    assert "missing_revision" in ready.exception_types


@requires_postgres
def test_operatorhub_repeated_import_preserves_history(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    sop_id = str(uuid.uuid4())
    number = f"SOP OH-REP-{uuid.uuid4().hex[:6]}"
    rows = [
        _sop(
            sop_id=sop_id,
            number=number,
            title="Repeatable SOP",
            revision=None,
            due_next=dt.date(2027, 3, 1),
        )
    ]
    monkeypatch.setattr(operatorhub_import, "extract_sops", lambda url=None: rows)

    preview = operatorhub_import.preview_operatorhub(db_session)
    source_id = preview.rows[0].source_id
    approval = operatorhub_import.create_approval(
        db_session,
        approved_source_ids=[source_id],
        actor=_actor(),
    )
    first = operatorhub_import.execute_import(
        db_session,
        approval.approval_id,
        confirm=True,
        approved_source_ids=[source_id],
        actor=_actor(),
    )
    assert first.status == "applied"
    assert first.created_count == 1
    doc_id = first.rows[0].document_id
    assert doc_id is not None

    document = db_session.get(ControlledDocument, doc_id)
    assert document is not None
    document.last_completed_on = dt.date(2025, 1, 15)
    db_session.flush()

    preview2 = operatorhub_import.preview_operatorhub(db_session)
    assert preview2.rows[0].disposition == "potential_update"
    assert preview2.rows[0].matched_document_id == doc_id

    approval2 = operatorhub_import.create_approval(
        db_session,
        approved_source_ids=[source_id],
        actor=_actor(),
    )
    second = operatorhub_import.execute_import(
        db_session,
        approval2.approval_id,
        confirm=True,
        approved_source_ids=[source_id],
        actor=_actor(),
    )
    assert second.status == "applied"
    assert second.updated_count == 1
    assert second.created_count == 0

    reloaded = db_session.get(ControlledDocument, doc_id)
    assert reloaded is not None
    assert reloaded.source_id == source_id_for_uuid(sop_id)
    assert reloaded.last_completed_on == dt.date(2025, 1, 15)
    assert reloaded.revision is None


@requires_postgres
def test_unusual_number_resolution(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    sop_id = str(uuid.uuid4())
    monkeypatch.setattr(
        operatorhub_import,
        "extract_sops",
        lambda url=None: [
            _sop(
                sop_id=sop_id,
                number="SOP AllItems.aspx",
                title="Odd number SOP",
                revision=None,
            )
        ],
    )
    preview = operatorhub_import.preview_operatorhub(db_session)
    assert preview.rows[0].import_ready is False
    assert "unusual_document_number" in preview.rows[0].exception_types
    preview2 = operatorhub_import.preview_operatorhub(
        db_session,
        resolutions={
            sop_id: OperatorHubRowResolution(
                acknowledge_unusual_number=True,
                reason="Legacy SharePoint list artifact acknowledged.",
            )
        },
    )
    assert preview2.rows[0].import_ready is True


# Mirrors the live OperatorHub defect: SharePoint URL stored as Sop.number (259 chars).
_OVERSIZED_PREFIX = (
    "SOP https://lcyelastomers0.sharepoint.com/sites/Procedures/procedure/"
    "Documents/Production/SBS%20and%20SIS%20Operations%20Manual/Forms/AllItems.aspx?"
)
OVERSIZED_DOCUMENT_NUMBER = (
    _OVERSIZED_PREFIX + ("n" * (259 - len(_OVERSIZED_PREFIX)))
)
assert len(OVERSIZED_DOCUMENT_NUMBER) == 259
assert "https://" in OVERSIZED_DOCUMENT_NUMBER


@requires_postgres
def test_preview_oversized_document_number_is_row_exception(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """259-char document number must not crash preview."""
    long_id = str(uuid.uuid4())
    valid_id = str(uuid.uuid4())
    valid_number = f"SOP OH-OK-{uuid.uuid4().hex[:6]}"
    monkeypatch.setattr(
        operatorhub_import,
        "extract_sops",
        lambda url=None: [
            _sop(
                sop_id=long_id,
                number=OVERSIZED_DOCUMENT_NUMBER,
                title="Oversized number SOP",
                revision=None,
            ),
            _sop(
                sop_id=valid_id,
                number=valid_number,
                title="Valid SOP",
                revision=None,
            ),
        ],
    )
    before = db_session.scalar(select(func.count()).select_from(ControlledDocument))
    preview = operatorhub_import.preview_operatorhub(db_session)
    after = db_session.scalar(select(func.count()).select_from(ControlledDocument))

    assert preview.extracted_count == 2
    assert before == after
    assert preview.persisted is False

    bad = next(row for row in preview.rows if row.sop_uuid == long_id)
    good = next(row for row in preview.rows if row.sop_uuid == valid_id)

    assert bad.document_number == OVERSIZED_DOCUMENT_NUMBER
    assert len(bad.document_number or "") == 259
    assert "document_number_too_long" in bad.exception_types
    assert "unusual_document_number" in bad.exception_types
    assert bad.import_ready is False
    assert bad.disposition == "manual_review"

    assert good.document_number == valid_number
    assert good.import_ready is True
    assert "document_number_too_long" not in good.exception_types


@requires_postgres
def test_preview_sharepoint_url_as_document_number(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    sop_id = str(uuid.uuid4())
    url_number = (
        "SOP https://lcyelastomers0.sharepoint.com/sites/Procedures/procedure/"
        "Documents/Production/Forms/AllItems.aspx"
    )
    monkeypatch.setattr(
        operatorhub_import,
        "extract_sops",
        lambda url=None: [
            _sop(
                sop_id=sop_id,
                number=url_number,
                title="URL-as-number SOP",
                revision=None,
            )
        ],
    )
    preview = operatorhub_import.preview_operatorhub(db_session)
    row = preview.rows[0]
    assert row.document_number == url_number
    assert "https://" in (row.document_number or "")
    assert "unusual_document_number" in row.exception_types
    if len(url_number) > 100:
        assert "document_number_too_long" in row.exception_types
        assert row.import_ready is False
    else:
        assert "document_number_too_long" not in row.exception_types
        assert row.import_ready is False


@requires_postgres
def test_preview_missing_document_number_and_title(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        operatorhub_import,
        "extract_sops",
        lambda url=None: [
            _sop(number="   ", title="", revision=None),
            _sop(
                number=f"SOP OH-MISS-{uuid.uuid4().hex[:6]}",
                title="Has title",
                revision=None,
            ),
        ],
    )
    preview = operatorhub_import.preview_operatorhub(db_session)
    assert preview.extracted_count == 2
    missing = next(row for row in preview.rows if not row.document_number)
    ready = next(row for row in preview.rows if row.import_ready)
    assert "missing_document_number" in missing.exception_types
    assert "missing_title" in missing.exception_types
    assert missing.import_ready is False
    assert missing.disposition == "manual_review"
    assert ready.import_ready is True


@requires_postgres
def test_preview_continues_after_multiple_malformed_rows(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    valid_a = f"SOP OH-A-{uuid.uuid4().hex[:6]}"
    valid_b = f"SOP OH-B-{uuid.uuid4().hex[:6]}"
    monkeypatch.setattr(
        operatorhub_import,
        "extract_sops",
        lambda url=None: [
            _sop(number=OVERSIZED_DOCUMENT_NUMBER, title="Long", revision=None),
            _sop(number="", title="", revision=None),
            _sop(number="SOP AllItems.aspx", title="Odd", revision=None),
            _sop(number=valid_a, title="Ready A", revision=None),
            _sop(number=valid_b, title="Ready B", revision=None),
        ],
    )
    preview = operatorhub_import.preview_operatorhub(db_session)
    assert preview.extracted_count == 5
    assert preview.summary.total_rows == 5
    assert preview.summary.import_ready_records == 2
    assert preview.summary.attention_records == 3
    assert all(row.disposition for row in preview.rows)
    ready_numbers = {row.document_number for row in preview.rows if row.import_ready}
    assert ready_numbers == {valid_a, valid_b}


@requires_postgres
def test_oversized_number_stays_excluded_from_execution(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    long_id = str(uuid.uuid4())
    monkeypatch.setattr(
        operatorhub_import,
        "extract_sops",
        lambda url=None: [
            _sop(
                sop_id=long_id,
                number=OVERSIZED_DOCUMENT_NUMBER,
                title="Cannot execute",
                revision=None,
            )
        ],
    )
    preview = operatorhub_import.preview_operatorhub(db_session)
    source_id = preview.rows[0].source_id
    assert preview.rows[0].import_ready is False

    # Acknowledging "unusual" must not clear document_number_too_long.
    preview2 = operatorhub_import.preview_operatorhub(
        db_session,
        resolutions={
            long_id: OperatorHubRowResolution(
                acknowledge_unusual_number=True,
                reason="Cannot fix length via acknowledgment.",
            )
        },
    )
    assert preview2.rows[0].import_ready is False
    assert "document_number_too_long" in preview2.rows[0].exception_types

    with pytest.raises(operatorhub_import.OperatorHubImportError) as err:
        operatorhub_import.create_approval(
            db_session,
            approved_source_ids=[source_id],
            resolutions={
                long_id: OperatorHubRowResolution(
                    acknowledge_unusual_number=True,
                    reason="Still blocked by length.",
                )
            },
            actor=_actor(),
        )
    assert err.value.error == "rows_not_importable"


@requires_postgres
def test_preview_does_not_write_documents(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        operatorhub_import,
        "extract_sops",
        lambda url=None: [
            _sop(number=OVERSIZED_DOCUMENT_NUMBER, title="Long", revision=None),
            _sop(
                number=f"SOP OH-NW-{uuid.uuid4().hex[:6]}",
                title="Valid",
                revision=None,
            ),
        ],
    )
    before_docs = db_session.scalar(select(func.count()).select_from(ControlledDocument))
    before_runs = db_session.scalar(select(func.count()).select_from(DocumentImportRun))
    preview = operatorhub_import.preview_operatorhub(db_session)
    after_docs = db_session.scalar(select(func.count()).select_from(ControlledDocument))
    after_runs = db_session.scalar(select(func.count()).select_from(DocumentImportRun))
    assert preview.persisted is False
    assert before_docs == after_docs
    assert before_runs == after_runs


def test_excel_import_preview_still_handles_missing_number() -> None:
    """OperatorHub fix must not alter Excel workbook preview behavior."""
    from openpyxl import Workbook

    from app.documents.import_preview import (
        CatalogClassification,
        CatalogDepartment,
        preview_workbook,
    )

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(
        [
            "Department",
            "Document Number",
            "Document Name",
            "Revision",
            "Document Type",
            "Owner",
            "Frequency",
            "Next Review Date",
            "Document Status",
        ]
    )
    sheet.append(
        [
            "Production",
            "",
            "Excel Missing Number",
            "A",
            "SOP",
            "Production",
            "Annual",
            "2027-01-01",
            "Active",
        ]
    )
    buffer = io.BytesIO()
    workbook.save(buffer)
    preview = preview_workbook(
        buffer.getvalue(),
        departments=[CatalogDepartment(1, "PROD", "Production", True)],
        classifications=[CatalogClassification(1, "CTRL", "Controlled", True)],
        register=[],
    )
    assert preview.summary.total_rows == 1
    warning_codes = {item.code for item in preview.rows[0].warnings}
    assert "missing_document_number" in warning_codes
    assert "Missing required" in preview.rows[0].exception_types
    assert preview.rows[0].import_ready is False
    assert preview.persisted is False
