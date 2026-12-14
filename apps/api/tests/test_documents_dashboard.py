"""DOCCTRL-050: compliance dashboard service and API."""

import datetime as dt
import sys
import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Connection, Engine, insert, select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.models import User, UserRole
from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.dashboard_service import build_compliance_dashboard
from app.documents.models import Department, DocumentReview
from app.documents.register_service import (
    archive_controlled_document,
    create_controlled_document,
)
from app.documents.schemas import ControlledDocumentArchive, ControlledDocumentCreate
from app.documents.service import Actor
from app.main import create_app
from app.safety.site_calendar import site_today

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
REVIEWER = "00000000-0000-4000-8000-000000000031"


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


def _ensure_reviewer(db: Session) -> None:
    user_id = uuid.UUID(REVIEWER)
    if db.get(User, user_id) is None:
        now = dt.datetime.now(dt.UTC)
        db.add(
            User(
                id=user_id,
                email="dash.reviewer@example.com",
                name="Dash Reviewer",
                status="active",
                password_hash=None,
                created_at=now,
                created_by="test",
                updated_at=now,
                updated_by="test",
            )
        )
        db.flush()
    if (
        db.scalar(
            select(UserRole.user_id).where(
                UserRole.user_id == user_id, UserRole.role_code == "DOCUMENT_CONTROL_USER"
            )
        )
        is None
    ):
        db.execute(
            insert(UserRole).values(
                user_id=user_id, role_code="DOCUMENT_CONTROL_USER", assigned_by="test"
            )
        )
        db.flush()


def _dept(db: Session, code: str) -> Department:
    row = db.scalar(select(Department).where(Department.code == code))
    assert row is not None
    return row


def _doc(
    db: Session,
    *,
    number: str,
    department: Department,
    due_next: dt.date | None,
    document_type: str = "sop",
    title: str | None = None,
):
    actor = Actor("00000000-0000-4000-8000-000000000001", dt.datetime.now(dt.UTC))
    return create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=number,
            title=title or number,
            department_id=department.id,
            document_type=document_type,
            revision="1",
            review_frequency_days=365,
            due_next=due_next,
            document_owner="Owner",
            sharepoint_url="https://contoso.sharepoint.com/sites/docs/x",
        ),
        actor,
    )


def test_dashboard_requires_view_permission() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user()
    with TestClient(app) as client:
        assert client.get("/api/v1/documents/dashboard").status_code == 403
    app.dependency_overrides.clear()


@requires_postgres
def test_dashboard_kpis_percentages_filters_and_trends(app: FastAPI, db_session: Session) -> None:
    _ensure_reviewer(db_session)
    qual = _dept(db_session, "QUAL")
    prod = _dept(db_session, "PROD")
    today = site_today(dt.datetime.now(dt.UTC))
    suffix = uuid.uuid4().hex[:8]
    current = _doc(
        db_session,
        number=f"DASH-CUR-{suffix}",
        department=qual,
        due_next=today + dt.timedelta(days=60),
    )
    due_soon = _doc(
        db_session,
        number=f"DASH-SOON-{suffix}",
        department=qual,
        due_next=today + dt.timedelta(days=10),
    )
    overdue = _doc(
        db_session,
        number=f"DASH-OVER-{suffix}",
        department=prod,
        due_next=today - dt.timedelta(days=5),
    )
    unscheduled = _doc(
        db_session,
        number=f"DASH-NONE-{suffix}",
        department=prod,
        due_next=None,
    )
    archived = _doc(
        db_session,
        number=f"DASH-ARCH-{suffix}",
        department=qual,
        due_next=today - dt.timedelta(days=5),
    )
    db_session.flush()

    archive_controlled_document(
        db_session,
        archived.id,
        ControlledDocumentArchive(version=archived.version, reason="Not in active metrics"),
        Actor("00000000-0000-4000-8000-000000000001", dt.datetime.now(dt.UTC)),
    )

    now = dt.datetime.now(dt.UTC)
    actor = Actor("00000000-0000-4000-8000-000000000001", now)
    open_review = DocumentReview(
        document_id=overdue.id,
        status="pending_approval",
        assigned_reviewer_user_id=REVIEWER,
        due_date=today - dt.timedelta(days=5),
        frequency_days_snapshot=365,
        requires_secondary_approval=True,
        version=1,
        created_at=now,
        created_by=actor.actor_id,
        updated_at=now,
        updated_by=actor.actor_id,
    )
    completed_at = dt.datetime(today.year, today.month, 1, 12, 0, tzinfo=dt.UTC) - dt.timedelta(
        days=40
    )
    completed = DocumentReview(
        document_id=current.id,
        status="completed",
        assigned_reviewer_user_id=REVIEWER,
        due_date=today - dt.timedelta(days=90),
        frequency_days_snapshot=365,
        outcome="no_change",
        completed_at=completed_at,
        version=1,
        created_at=now,
        created_by=actor.actor_id,
        updated_at=now,
        updated_by=actor.actor_id,
    )
    db_session.add(open_review)
    db_session.add(completed)
    db_session.flush()

    dashboard = build_compliance_dashboard(db_session, today=today)
    numbers = {item.document_number for item in dashboard.items}
    assert current.document_number in numbers
    assert due_soon.document_number in numbers
    assert overdue.document_number in numbers
    assert unscheduled.document_number in numbers
    assert archived.document_number not in numbers
    assert dashboard.kpis.total_active >= 4
    assert dashboard.kpis.current >= 1
    assert dashboard.kpis.due_soon >= 1
    assert dashboard.kpis.overdue >= 1
    assert dashboard.kpis.unscheduled >= 1
    assert dashboard.kpis.awaiting_approval >= 1
    assert sum(slice.count for slice in dashboard.compliance) == dashboard.kpis.total_active
    assert abs(sum(slice.percent for slice in dashboard.compliance) - 100.0) < 0.2
    assert sum(row.total for row in dashboard.by_department) == dashboard.kpis.total_active
    dept_count = len(list(db_session.scalars(select(Department))))
    assert len(dashboard.by_department) == dept_count
    assert dashboard.kpis.awaiting_assignment >= 0
    assert [item.document_number for item in dashboard.items if suffix in item.document_number] == [
        overdue.document_number,
        due_soon.document_number,
        current.document_number,
        unscheduled.document_number,
    ]

    scoped = build_compliance_dashboard(db_session, today=today, q=suffix)
    assert scoped.kpis.total_active == 4
    assert scoped.kpis.current == 1
    assert scoped.kpis.due_soon == 1
    assert scoped.kpis.overdue == 1
    assert scoped.kpis.unscheduled == 1
    assert scoped.kpis.awaiting_approval == 1

    soon_due = due_soon.due_next
    assert soon_due is not None
    soon_month = next(
        row
        for row in scoped.upcoming_by_month
        if row.year == soon_due.year and row.month == soon_due.month
    )
    assert soon_month.count == 1
    current_due = current.due_next
    assert current_due is not None
    current_month = next(
        row
        for row in scoped.upcoming_by_month
        if row.year == current_due.year and row.month == current_due.month
    )
    assert current_month.count == 1
    assert len(scoped.upcoming_by_month) == 12
    assert len(scoped.completion_trend) == 12
    completed_site = site_today(completed_at)
    completed_month = next(
        row
        for row in scoped.completion_trend
        if row.year == completed_site.year and row.month == completed_site.month
    )
    assert completed_month.count == 1
    assert sum(row.count for row in scoped.completion_trend) == 1

    overdue_only = build_compliance_dashboard(
        db_session, today=today, q=suffix, review_compliance_filter="overdue"
    )
    assert [item.document_number for item in overdue_only.items] == [overdue.document_number]
    assert overdue_only.kpis.total_active == 4

    searched = build_compliance_dashboard(db_session, today=today, q=due_soon.document_number)
    assert searched.kpis.total_active == 1
    assert searched.items[0].document_number == due_soon.document_number

    by_dept = build_compliance_dashboard(db_session, today=today, q=suffix, department_id=prod.id)
    assert by_dept.kpis.total_active == 2
    assert {item.document_number for item in by_dept.items} == {
        overdue.document_number,
        unscheduled.document_number,
    }

    awaiting = build_compliance_dashboard(db_session, today=today, q=suffix, awaiting_approval=True)
    assert [item.document_number for item in awaiting.items] == [overdue.document_number]

    by_reviewer = build_compliance_dashboard(
        db_session,
        today=today,
        q=suffix,
        assigned_reviewer_user_id=REVIEWER,
    )
    assert [item.document_number for item in by_reviewer.items] == [overdue.document_number]
    assert by_reviewer.kpis.total_active == 4

    empty = build_compliance_dashboard(db_session, today=today, q="no-such-document-xyz")
    assert empty.kpis.total_active == 0
    assert empty.items == []
    assert all(slice.count == 0 for slice in empty.compliance)
    assert sum(row.total for row in empty.by_department) == 0

    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/documents/dashboard",
            params={
                "q": suffix,
                "reviewStatus": "due_soon",
                "documentType": "sop",
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["kpis"]["dueSoon"] == 1
        assert body["dueSoonDays"] == 30
        assert [item["documentNumber"] for item in body["items"]] == [due_soon.document_number]
        assert len(body["byDepartment"]) == dept_count
        assert "awaitingAssignment" in body["kpis"]
    app.dependency_overrides.clear()


def test_dashboard_empty_dataset_shape() -> None:
    """Unit-level month helpers stay stable for empty completions."""
    from app.documents.dashboard_service import _add_months, _month_label, _percent

    assert _add_months(2026, 12, 1) == (2027, 1)
    assert _month_label(2026, 4) == "Apr 2026"
    assert _percent(0, 0) == 0.0
    assert _percent(1, 4) == 25.0
