"""Document Control production vs department workspace scoping."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator

import pytest
from postgres_support import requires_postgres
from sqlalchemy import Connection, Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.documents.department_scope import parse_department_scope
from app.documents.models import Department
from app.documents.reference import PRODUCTION_DEPARTMENT_CODE
from app.documents.dashboard_service import build_compliance_dashboard
from app.documents.register_service import create_controlled_document, list_controlled_documents
from app.documents.review_service import list_review_history, list_tracker
from app.documents.schemas import ControlledDocumentCreate
from app.documents.service import Actor


def test_parse_department_scope() -> None:
    assert parse_department_scope(None) == "all"
    assert parse_department_scope("production") == "production"
    assert parse_department_scope("departments") == "departments"
    with pytest.raises(ValueError):
        parse_department_scope("other")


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


@requires_postgres
def test_register_and_tracker_respect_department_scope(db_session: Session) -> None:
    actor = Actor(str(uuid.uuid4()), dt.datetime.now(dt.UTC))
    prod = db_session.scalar(select(Department).where(Department.code == PRODUCTION_DEPARTMENT_CODE))
    qual = db_session.scalar(select(Department).where(Department.code == "QUAL"))
    assert prod is not None and qual is not None

    token = uuid.uuid4().hex[:6]
    create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"PROD-WS-{token}",
            title="Prod workspace SOP",
            department_id=prod.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Owner",
            sharepoint_url="https://contoso.sharepoint.com/sites/docs/prod-ws",
        ),
        actor,
    )
    create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"QUAL-WS-{token}",
            title="Qual workspace doc",
            department_id=qual.id,
            document_type="procedure",
            revision="1",
            review_frequency_days=365,
            document_owner="Owner",
            sharepoint_url="https://contoso.sharepoint.com/sites/docs/qual-ws",
        ),
        actor,
    )
    db_session.flush()

    prod_docs = list_controlled_documents(db_session, department_scope="production")
    assert all(d.department_code == "PROD" for d in prod_docs.documents)
    assert any(d.document_number.startswith("PROD-WS-") for d in prod_docs.documents)
    assert not any(d.document_number.startswith("QUAL-WS-") for d in prod_docs.documents)

    dept_docs = list_controlled_documents(db_session, department_scope="departments")
    assert all(d.department_code != "PROD" for d in dept_docs.documents)
    assert any(d.document_number.startswith("QUAL-WS-") for d in dept_docs.documents)
    assert not any(d.document_number.startswith("PROD-WS-") for d in dept_docs.documents)

    all_docs = list_controlled_documents(db_session, department_scope="all")
    numbers = {d.document_number for d in all_docs.documents}
    assert f"PROD-WS-{token}" in numbers
    assert f"QUAL-WS-{token}" in numbers

    prod_tracker = list_tracker(db_session, department_scope="production")
    assert all(i.department_code == "PROD" for i in prod_tracker.items)
    assert any(i.document_number.startswith("PROD-WS-") for i in prod_tracker.items)
    assert not any(i.document_number.startswith("QUAL-WS-") for i in prod_tracker.items)

    dept_tracker = list_tracker(db_session, department_scope="departments")
    assert all(i.department_code != "PROD" for i in dept_tracker.items)
    assert any(i.document_number.startswith("QUAL-WS-") for i in dept_tracker.items)
    assert not any(i.document_number.startswith("PROD-WS-") for i in dept_tracker.items)

    prod_history = list_review_history(db_session, department_scope="production", limit=50)
    assert all(r.department_code == "PROD" for r in prod_history.reviews)
    dept_history = list_review_history(db_session, department_scope="departments", limit=50)
    assert all(r.department_code != "PROD" for r in dept_history.reviews)

    plant = build_compliance_dashboard(db_session, department_scope="all")
    production = build_compliance_dashboard(db_session, department_scope="production")
    qms = build_compliance_dashboard(db_session, department_scope="departments")
    assert all(i.department_code == "PROD" for i in production.items)
    assert all(i.department_code != "PROD" for i in qms.items)
    assert (
        production.kpis.total_active + qms.kpis.total_active == plant.kpis.total_active
    )
    assert (
        production.kpis.overdue + qms.kpis.overdue == plant.kpis.overdue
    )
    assert (
        production.kpis.awaiting_approval + qms.kpis.awaiting_approval
        == plant.kpis.awaiting_approval
    )
    assert production.kpis.awaiting_assignment >= 0
    assert any(i.document_number.startswith("PROD-WS-") for i in production.items)
    assert any(i.document_number.startswith("QUAL-WS-") for i in qms.items)
    assert not any(i.document_number.startswith("QUAL-WS-") for i in production.items)
    assert not any(i.document_number.startswith("PROD-WS-") for i in qms.items)
