"""Document Control workbook-field alignment (migration 0025)."""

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
from sqlalchemy import Connection, Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.audit.models import AuditEvent
from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.classification_service import (
    ClassificationRuleError,
    create_classification,
    deactivate_classification,
    list_classification_reference,
    list_classifications,
    reactivate_classification,
    update_classification,
)
from app.documents.models import Department, DocumentClassification
from app.documents.reference import CLASSIFICATIONS, DOCUMENT_TYPES
from app.documents.register_service import create_controlled_document, list_controlled_documents
from app.documents.review_schedule import (
    add_calendar_months,
    advance_by_frequency,
    calculate_next_review_schedule,
    format_frequency_label,
)
from app.documents.schemas import (
    ClassificationCreate,
    ClassificationUpdate,
    ControlledDocumentCreate,
)
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
ACTOR_ID = "00000000-0000-4000-8000-000000000061"
MIGRATION_0025 = next(
    (Path(__file__).parents[1] / "alembic" / "versions").glob(
        "*-0025_document_control_workbook_fields.py"
    )
)


def test_workbook_migration_is_additive() -> None:
    source = MIGRATION_0025.read_text(encoding="utf-8")
    assert 'revision: str = "0025"' in source
    assert 'down_revision: str | Sequence[str] | None = "0024"' in source
    assert "document_classifications" in source
    assert "revision_effective_date" in source
    assert "review_frequency_unit" in source
    assert "frequency_unit_snapshot" in source
    upgrade_body = source.split("def upgrade")[1].split("def downgrade")[0]
    assert "op.drop_table" not in upgrade_body
    assert "drop_column" not in upgrade_body


def test_expanded_document_types_include_workbook_codes() -> None:
    for code in (
        "method",
        "matrix",
        "register",
        "map",
        "evaluation",
        "reference",
        "chart",
        "rms",
    ):
        assert code in DOCUMENT_TYPES


def test_seed_classification_catalog_codes() -> None:
    assert [code for code, _, _ in CLASSIFICATIONS] == ["CTRL", "REF", "EXT", "INFO"]


def test_calendar_frequency_math_and_labels() -> None:
    assert add_calendar_months(dt.date(2024, 1, 31), 1) == dt.date(2024, 2, 29)
    assert add_calendar_months(dt.date(2024, 1, 31), 12) == dt.date(2025, 1, 31)
    assert advance_by_frequency(dt.date(2026, 3, 15), 6, "months") == dt.date(2026, 9, 15)
    assert advance_by_frequency(dt.date(2026, 3, 15), 1, "years") == dt.date(2027, 3, 15)
    assert advance_by_frequency(dt.date(2026, 3, 15), 365, "days") == dt.date(2027, 3, 15)
    assert format_frequency_label(1, "years") == "Annual"
    assert format_frequency_label(2, "years") == "Biennial"
    assert format_frequency_label(6, "months") == "Semi-annual"

    completed = dt.datetime(2026, 6, 20, 15, 0, tzinfo=dt.UTC)
    annual = calculate_next_review_schedule(
        previous_due_next=dt.date(2026, 1, 15),
        review_frequency_days=1,
        completed_at=completed,
        review_frequency_unit="years",
    )
    assert annual.next_due_date == dt.date(2027, 1, 15)
    assert annual.mode == "anniversary_preserved"

    monthly = calculate_next_review_schedule(
        previous_due_next=None,
        review_frequency_days=6,
        completed_at=completed,
        review_frequency_unit="months",
    )
    assert monthly.next_due_date == dt.date(2026, 12, 20)
    assert monthly.mode == "from_completion_date"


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


def _classification(db: Session, code: str = "CTRL") -> DocumentClassification:
    row = db.scalar(select(DocumentClassification).where(DocumentClassification.code == code))
    assert row is not None
    return row


@requires_postgres
def test_seeded_classifications_and_crud(db_session: Session) -> None:
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))
    seeded = list_classification_reference(db_session)
    codes = {row.code for row in seeded.classifications}
    assert {"CTRL", "REF", "EXT", "INFO"} <= codes

    created = create_classification(
        db_session,
        ClassificationCreate(code="temp", name="Temporary", display_order=50),
        actor,
    )
    db_session.commit()
    assert created.code == "TEMP"
    assert created.active is True

    with pytest.raises(ClassificationRuleError) as duplicate:
        create_classification(
            db_session,
            ClassificationCreate(code="TEMP", name="Dup", display_order=51),
            actor,
        )
    assert duplicate.value.error == "code_taken"
    db_session.rollback()

    updated = update_classification(
        db_session,
        created.id,
        ClassificationUpdate(name="Temporary Label", display_order=51),
        actor,
    )
    db_session.commit()
    assert updated.name == "Temporary Label"

    inactive = deactivate_classification(db_session, created.id, actor)
    db_session.commit()
    assert inactive.active is False
    reference = list_classification_reference(db_session).classifications
    assert all(row.code != "TEMP" for row in reference)
    assert any(
        row.code == "TEMP" and not row.active
        for row in list_classifications(db_session, active="all").classifications
    )

    active_again = reactivate_classification(db_session, created.id, actor)
    db_session.commit()
    assert active_again.active is True

    events = list(
        db_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.entity_type == "documents.document_classification")
            .where(AuditEvent.entity_key == f"document-classifications/{created.id}")
            .order_by(AuditEvent.id)
        )
    )
    assert len(events) >= 3
    assert events[0].action == "create"


@requires_postgres
def test_register_accepts_workbook_fields(db_session: Session) -> None:
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))
    classification = _classification(db_session)
    created = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="MTH-900",
            title="Lab Method",
            department_id=_dept(db_session).id,
            document_type="method",
            classification_id=classification.id,
            revision="New",
            revision_effective_date=dt.date(2026, 1, 5),
            review_frequency_days=1,
            review_frequency_unit="years",
            due_next=dt.date(2027, 1, 5),
            document_owner="Jennifer Workbook",
            sharepoint_url="https://contoso.sharepoint.com/sites/docs/MTH-900",
        ),
        actor,
    )
    db_session.commit()
    assert created.document_type == "method"
    assert created.revision == "New"
    assert created.revision_effective_date == dt.date(2026, 1, 5)
    assert created.review_frequency_unit == "years"
    assert created.classification_id == classification.id
    assert created.classification_code == "CTRL"
    assert created.document_owner == "Jennifer Workbook"

    listed = list_controlled_documents(
        db_session,
        classification_id=classification.id,
        document_type="method",
        status="active",
    )
    assert any(row.id == created.id for row in listed.documents)


@requires_postgres
def test_classification_admin_http_flow(app: FastAPI) -> None:
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW, P.DOCUMENT_CONTROL_ADMIN
    )
    with TestClient(app) as client:
        listed = client.get("/api/v1/documents/classifications?active=all")
        assert listed.status_code == 200
        assert len(listed.json()["classifications"]) >= 4

        created = client.post(
            "/api/v1/documents/classifications",
            json={"name": "Legacy Archive", "code": "LACY", "displayOrder": 80},
            headers=HEADERS,
        )
        assert created.status_code == 201
        body = created.json()
        assert body["code"] == "LACY"

        patched = client.patch(
            f"/api/v1/documents/classifications/{body['id']}",
            json={"name": "Legacy", "displayOrder": 81},
            headers=HEADERS,
        )
        assert patched.status_code == 200
        assert patched.json()["name"] == "Legacy"

        deactivated = client.post(
            f"/api/v1/documents/classifications/{body['id']}/deactivate",
            headers=HEADERS,
        )
        assert deactivated.status_code == 200
        assert deactivated.json()["active"] is False

        reference = client.get("/api/v1/documents/classifications/reference")
        assert reference.status_code == 200
        assert all(row["code"] != "LACY" for row in reference.json()["classifications"])
