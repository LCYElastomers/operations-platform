"""DOCCTRL-080: Document Control review-due reminders."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from postgres_support import requires_postgres
from sqlalchemy import Connection, Engine, insert, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.auth.models import User, UserRole
from app.documents import reminders
from app.documents.models import Department, DocumentReview
from app.documents.register_service import (
    archive_controlled_document,
    create_controlled_document,
)
from app.documents.review_service import (
    create_review,
    prepare_signoff,
    sign_off,
    start_review,
)
from app.documents.schemas import (
    ControlledDocumentArchive,
    ControlledDocumentCreate,
    DocumentReviewCreate,
    DocumentReviewSignOff,
    DocumentReviewVersioned,
)
from app.documents.service import Actor
from app.notifications import registry
from app.notifications.models import NotificationEvent, NotificationOutbox, NotificationWorkflow
from app.notifications.publisher import has_enabled_workflow, publish_notification_event
from app.notifications.service import Actor as NotificationActor
from app.notifications.service import publish_revision, update_workflow

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
MIGRATION_0029 = next(VERSIONS.glob("*-0029_document_control_review_reminders.py"))

REVIEWER = "00000000-0000-4000-8000-000000000031"
OWNER_USER = "00000000-0000-4000-8000-000000000032"
ACTOR_ID = "00000000-0000-4000-8000-000000000001"

REMINDER_EVENTS = (
    reminders.EVENT_DUE_IN_60,
    reminders.EVENT_DUE_IN_30,
    reminders.EVENT_DUE_IN_7,
    reminders.EVENT_OVERDUE,
)


def test_reminder_events_are_registered() -> None:
    for code in REMINDER_EVENTS:
        assert code in registry.BY_CODE
        assert registry.BY_CODE[code].module_code == "documentControl"
        assert "reminder.days_until" in registry.BY_CODE[code].variables
    assert "psm.action.due_soon" in registry.BY_CODE


def test_reminder_migration_source_shape() -> None:
    source = MIGRATION_0029.read_text(encoding="utf-8")
    assert 'revision: str = "0029"' in source
    assert 'down_revision: str | Sequence[str] | None = "0028"' in source
    for code in REMINDER_EVENTS:
        assert code in source
    assert '"enabled": False' in source
    assert "overdue_interval_days" in source
    assert "general_findings" not in source


def test_overdue_period_buckets() -> None:
    assert reminders._overdue_period(1, 7) == 0
    assert reminders._overdue_period(7, 7) == 0
    assert reminders._overdue_period(8, 7) == 1
    assert reminders._overdue_period(14, 7) == 1
    assert reminders._overdue_period(15, 7) == 2
    assert reminders._overdue_period(1, 14) == 0
    assert reminders._overdue_period(15, 14) == 1


def test_chicago_date_boundary_helper() -> None:
    from app.safety.site_calendar import SITE_TIME_ZONE, site_today

    # 2026-12-10 05:30 UTC is still 2026-12-09 in America/Chicago (CST).
    evening_utc = dt.datetime(2026, 12, 10, 5, 30, tzinfo=dt.UTC)
    assert site_today(evening_utc) == dt.date(2026, 12, 9)
    assert evening_utc.astimezone(SITE_TIME_ZONE).date() == dt.date(2026, 12, 9)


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


def _ensure_user(
    db: Session,
    user_id: str,
    email: str,
    *,
    name: str,
    roles: tuple[str, ...] = ("DOCUMENT_CONTROL_USER",),
) -> uuid.UUID:
    user_uuid = uuid.UUID(user_id)
    existing = db.get(User, user_uuid)
    now = dt.datetime.now(dt.UTC)
    if existing is None:
        db.add(
            User(
                id=user_uuid,
                email=email.lower(),
                name=name,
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
        already = db.scalar(
            select(UserRole.user_id).where(
                UserRole.user_id == user_uuid, UserRole.role_code == role
            )
        )
        if already is None:
            db.execute(
                insert(UserRole).values(
                    user_id=user_uuid, role_code=role, assigned_by="test"
                )
            )
    db.flush()
    return user_uuid


def _document(
    db: Session,
    *,
    due_next: dt.date | None,
    owner: str = "Owner Name",
    secondary: bool = False,
):
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))
    qual = db.scalar(select(Department).where(Department.code == "QUAL"))
    assert qual is not None
    _ensure_user(db, REVIEWER, "reminder-reviewer@example.com", name="Reminder Reviewer")
    _ensure_user(db, OWNER_USER, "owner.user@example.com", name="Owner Name")
    doc = create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=f"REM-{uuid.uuid4().hex[:8]}",
            title="Reminder Target",
            department_id=qual.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            due_next=due_next,
            document_owner=owner,
            sharepoint_url="https://contoso.sharepoint.com/sites/docs/x",
            requires_secondary_approval=secondary,
        ),
        actor,
    )
    db.flush()
    return doc, actor


def _enable_reminder_workflow(db: Session, event_code: str) -> NotificationWorkflow:
    workflow = db.scalar(
        select(NotificationWorkflow).where(NotificationWorkflow.event_type_code == event_code)
    )
    assert workflow is not None
    draft_id = db.execute(
        text(
            "SELECT id FROM notifications.email_template_revisions "
            "WHERE template_id = :tid AND status = 'draft' ORDER BY id LIMIT 1"
        ),
        {"tid": workflow.template_id},
    ).scalar_one()
    actor = NotificationActor(actor_id="fixture", user_id=uuid.uuid4())
    publish_revision(
        db,
        workflow.template_id,
        int(draft_id),
        actor=actor,
        event_type_code=event_code,
    )
    update_workflow(
        db,
        workflow.id,
        actor=actor,
        display_name=None,
        enabled=True,
        delivery_timing_code=None,
        schedule_config_json=workflow.schedule_config_json,
        recipient_rules=None,
    )
    db.flush()
    assert has_enabled_workflow(db, event_code)
    return workflow


@requires_postgres
def test_fixed_milestones_and_disabled_workflows(db_session: Session) -> None:
    today = dt.date(2028, 1, 1)
    _document(db_session, due_next=today + dt.timedelta(days=60), owner="Owner Name")
    _document(db_session, due_next=today + dt.timedelta(days=30), owner="Owner Name")
    _document(db_session, due_next=today + dt.timedelta(days=7), owner="Owner Name")
    result = reminders.run_reminders(db_session, today=today, dry_run=True)
    assert {c.event_type_code for c in result.skipped_disabled} >= {
        reminders.EVENT_DUE_IN_60,
        reminders.EVENT_DUE_IN_30,
        reminders.EVENT_DUE_IN_7,
    }
    assert result.queued == []


@requires_postgres
def test_sixty_thirty_seven_and_overdue_when_enabled(db_session: Session) -> None:
    today = dt.date(2028, 6, 1)
    for event in REMINDER_EVENTS:
        _enable_reminder_workflow(db_session, event)

    d60, _ = _document(db_session, due_next=today + dt.timedelta(days=60), owner="Owner Name")
    d30, _ = _document(db_session, due_next=today + dt.timedelta(days=30), owner="Owner Name")
    d7, _ = _document(db_session, due_next=today + dt.timedelta(days=7), owner="Owner Name")
    dover, _ = _document(db_session, due_next=today - dt.timedelta(days=3), owner="Owner Name")

    result = reminders.run_reminders(db_session, today=today, dry_run=False)
    ours = {c.document_id: c for c in result.queued if c.document_id in {d60.id, d30.id, d7.id, dover.id}}
    assert set(ours) == {d60.id, d30.id, d7.id, dover.id}
    assert ours[d60.id].event_type_code == reminders.EVENT_DUE_IN_60
    assert ours[d30.id].event_type_code == reminders.EVENT_DUE_IN_30
    assert ours[d7.id].event_type_code == reminders.EVENT_DUE_IN_7
    assert ours[dover.id].event_type_code == reminders.EVENT_OVERDUE


@requires_postgres
def test_configurable_overdue_interval_and_duplicate_prevention(db_session: Session) -> None:
    today = dt.date(2028, 7, 1)
    workflow = _enable_reminder_workflow(db_session, reminders.EVENT_OVERDUE)
    actor = NotificationActor(actor_id="fixture", user_id=uuid.uuid4())
    update_workflow(
        db_session,
        workflow.id,
        actor=actor,
        display_name=None,
        enabled=True,
        delivery_timing_code=None,
        schedule_config_json={"overdue_interval_days": 14},
        recipient_rules=None,
    )
    assert reminders.overdue_interval_days(db_session) == 14

    doc, _ = _document(db_session, due_next=today - dt.timedelta(days=2), owner="Owner Name")
    first = reminders.run_reminders(db_session, today=today, dry_run=False)
    first_ours = [c for c in first.queued if c.document_id == doc.id]
    assert len(first_ours) == 1

    second = reminders.run_reminders(db_session, today=today, dry_run=False)
    assert [c for c in second.queued if c.document_id == doc.id] == []
    assert any(c.document_id == doc.id for c in second.skipped_duplicate)

    # Same overdue period (days 1-14) — still duplicate.
    same_period = reminders.run_reminders(
        db_session, today=today + dt.timedelta(days=10), dry_run=False
    )
    assert [c for c in same_period.queued if c.document_id == doc.id] == []
    assert any(c.document_id == doc.id for c in same_period.skipped_duplicate)

    # Next period after 14 days overdue.
    next_period = reminders.run_reminders(
        db_session, today=today + dt.timedelta(days=14), dry_run=False
    )
    assert len([c for c in next_period.queued if c.document_id == doc.id]) == 1


@requires_postgres
def test_dry_run_writes_nothing(db_session: Session) -> None:
    today = dt.date(2028, 8, 1)
    _enable_reminder_workflow(db_session, reminders.EVENT_DUE_IN_30)
    _document(db_session, due_next=today + dt.timedelta(days=30), owner="Owner Name")
    before = db_session.scalar(select(NotificationEvent.id).limit(1))
    result = reminders.run_reminders(db_session, today=today, dry_run=True)
    assert len(result.queued) == 1
    after_events = list(
        db_session.scalars(
            select(NotificationEvent).where(
                NotificationEvent.event_type_code == reminders.EVENT_DUE_IN_30
            )
        )
    )
    assert after_events == []
    assert before == db_session.scalar(select(NotificationEvent.id).limit(1))
    outbox_for_reminder = db_session.scalars(
        select(NotificationOutbox.id)
        .join(NotificationEvent, NotificationEvent.id == NotificationOutbox.notification_event_id)
        .where(NotificationEvent.event_type_code == reminders.EVENT_DUE_IN_30)
    ).all()
    assert outbox_for_reminder == []


@requires_postgres
def test_unscheduled_archived_and_missing_recipients(db_session: Session) -> None:
    today = dt.date(2028, 9, 1)
    _enable_reminder_workflow(db_session, reminders.EVENT_DUE_IN_30)
    _document(db_session, due_next=None, owner="Owner Name")
    archived, actor = _document(
        db_session, due_next=today + dt.timedelta(days=30), owner="Owner Name"
    )
    archive_controlled_document(
        db_session,
        archived.id,
        ControlledDocumentArchive(version=archived.version, reason="Retired"),
        actor,
    )
    # Active due-soon but owner text does not resolve to a platform user and
    # department distribution emails are empty → unresolved.
    _document(db_session, due_next=today + dt.timedelta(days=30), owner="Nobody Matching")

    result = reminders.run_reminders(db_session, today=today, dry_run=False)
    assert result.queued == []
    assert len(result.unresolved_recipients) == 1
    assert result.unresolved_recipients[0].document_number.startswith("REM-")


@requires_postgres
def test_open_review_uses_assigned_reviewer_and_pending_approval_not_complete(
    db_session: Session,
) -> None:
    today = dt.date(2028, 10, 1)
    _enable_reminder_workflow(db_session, reminders.EVENT_OVERDUE)
    doc, actor = _document(
        db_session,
        due_next=today - dt.timedelta(days=5),
        owner="Nobody Matching",
        secondary=True,
    )
    reviewer = Actor(REVIEWER, actor.now)
    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        actor,
    )
    started = start_review(
        db_session, review.id, DocumentReviewVersioned(version=review.version), reviewer
    )
    ready = prepare_signoff(
        db_session, review.id, DocumentReviewVersioned(version=started.version), reviewer
    )
    pending = sign_off(
        db_session,
        review.id,
        DocumentReviewSignOff(
            version=ready.version, revision=doc.revision, revision_acknowledged=True
        ),
        reviewer,
    )
    assert pending.status == "pending_approval"
    open_row = db_session.get(DocumentReview, review.id)
    assert open_row is not None and open_row.status == "pending_approval"

    result = reminders.run_reminders(db_session, today=today, dry_run=False)
    ours = [c for c in result.queued if c.document_id == doc.id]
    assert len(ours) == 1
    assert ours[0].open_review_id == review.id
    assert "reminder-reviewer@example.com" in ours[0].recipient_summary
    assert ours[0].payload["assigned_user_id"] == REVIEWER


@requires_postgres
def test_already_queued_and_concurrent_idempotency(db_session: Session) -> None:
    today = dt.date(2028, 11, 1)
    _enable_reminder_workflow(db_session, reminders.EVENT_DUE_IN_7)
    doc, _ = _document(db_session, due_next=today + dt.timedelta(days=7), owner="Owner Name")
    key = reminders._fixed_key(reminders.EVENT_DUE_IN_7, doc.id, doc.due_next, 7)
    publish_notification_event(
        db_session,
        event_type_code=reminders.EVENT_DUE_IN_7,
        entity_type=reminders.ENTITY_DOCUMENT,
        entity_id=str(doc.id),
        entity_reference=doc.document_number,
        payload={"document.number": doc.document_number},
        actor_user_id=None,
        idempotency_key=key,
    )
    result = reminders.run_reminders(db_session, today=today, dry_run=False)
    assert result.queued == []
    assert len(result.skipped_duplicate) == 1

    # Second publish with same key is a no-op (retry / concurrent).
    again = publish_notification_event(
        db_session,
        event_type_code=reminders.EVENT_DUE_IN_7,
        entity_type=reminders.ENTITY_DOCUMENT,
        entity_id=str(doc.id),
        entity_reference=doc.document_number,
        payload={"document.number": "CHANGED"},
        actor_user_id=None,
        idempotency_key=key,
    )
    assert again is not None
    events = list(
        db_session.scalars(
            select(NotificationEvent).where(NotificationEvent.idempotency_key == key)
        )
    )
    assert len(events) == 1
    assert events[0].payload_json["document.number"] == doc.document_number
