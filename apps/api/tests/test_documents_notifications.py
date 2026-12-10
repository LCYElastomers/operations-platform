"""DOCCTRL-070: Document Control notification integration."""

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
from app.documents import notifications as document_notifications
from app.documents.models import Department
from app.documents.register_service import (
    archive_controlled_document,
    create_controlled_document,
)
from app.documents.review_service import (
    add_action,
    approve,
    create_review,
    prepare_signoff,
    reassign,
    resolve_action,
    sign_off,
    start_review,
)
from app.documents.schemas import (
    ControlledDocumentArchive,
    ControlledDocumentCreate,
    DocumentReviewActionCreate,
    DocumentReviewActionResolve,
    DocumentReviewApprove,
    DocumentReviewCreate,
    DocumentReviewReassign,
    DocumentReviewSignOff,
    DocumentReviewVersioned,
)
from app.documents.service import Actor
from app.notifications import registry, templates
from app.notifications.models import (
    NotificationEvent,
    NotificationOutbox,
    NotificationWorkflow,
    WorkflowRecipientRule,
)
from app.notifications.publisher import has_enabled_workflow, publish_notification_event
from app.notifications.recipients import resolve_recipients
from app.notifications.service import Actor as NotificationActor
from app.notifications.service import publish_revision, update_workflow

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
MIGRATION_0028 = next(VERSIONS.glob("*-0028_document_control_notifications.py"))

REVIEWER = "00000000-0000-4000-8000-000000000021"
REVIEWER_B = "00000000-0000-4000-8000-000000000022"
APPROVER = "00000000-0000-4000-8000-000000000023"
ACTOR_ID = "00000000-0000-4000-8000-000000000001"

DOCCTRL_EVENTS = (
    document_notifications.EVENT_REVIEW_ASSIGNED,
    document_notifications.EVENT_REVIEW_REASSIGNED,
    document_notifications.EVENT_CHANGES_REQUIRED,
    document_notifications.EVENT_READY_FOR_SIGNOFF,
    document_notifications.EVENT_APPROVAL_REQUESTED,
    document_notifications.EVENT_REVIEW_COMPLETED,
    document_notifications.EVENT_DOCUMENT_ARCHIVED,
)


def test_document_control_events_are_registered() -> None:
    for code in DOCCTRL_EVENTS:
        assert code in registry.BY_CODE
        event = registry.BY_CODE[code]
        assert event.module_code == "documentControl"
        assert set(registry.COMMON_VARIABLES) <= set(event.variables)
        assert "document.number" in event.variables
        assert "review.url" in event.variables
    # Existing Safety/Quality/PSM registrations remain.
    assert "psm.action.assigned" in registry.BY_CODE
    assert registry.BY_CODE["psm.action.assigned"].module_code == "psm"


def test_document_control_templates_render_without_sensitive_fields() -> None:
    subject = templates.render(
        "SOP Review Assigned: {{document.number}}",
        {
            "document": {"number": "QMS-001", "title": "Document Control Procedure"},
            "recipient": {"name": "Pat"},
        },
    )
    assert subject == "SOP Review Assigned: QMS-001"
    html = templates.render(
        "<p>{{document.title}}</p><p>{{review.due_date}}</p>",
        {
            "document": {"title": "Document Control Procedure"},
            "review": {"due_date": "2028-12-30"},
        },
    )
    assert "Document Control Procedure" in html
    assert "2028-12-30" in html
    source = MIGRATION_0028.read_text(encoding="utf-8")
    assert "general_findings" not in source
    assert "reviewer_notes" not in source
    assert "proposed_change" not in source
    assert "operator_feedback" not in source


def test_document_control_migration_source_shape() -> None:
    source = MIGRATION_0028.read_text(encoding="utf-8")
    assert 'revision: str = "0028"' in source
    assert 'down_revision: str | Sequence[str] | None = "0027"' in source
    for code in DOCCTRL_EVENTS:
        assert code in source
    assert '"enabled": False' in source
    assert '"status": "draft"' in source
    assert "DOCUMENT_CONTROL_ADMIN" in source
    assert "assigned_user" in source
    assert "specific_role" in source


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
    else:
        existing.email = email.lower()
        existing.name = name
        existing.status = "active"
        existing.updated_at = now
        existing.updated_by = "test"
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


def _document(db: Session, *, secondary: bool = False):
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))
    qual = db.scalar(select(Department).where(Department.code == "QUAL"))
    assert qual is not None
    # Actor must exist: notification_events.actor_user_id FKs to core.users.
    _ensure_user(
        db,
        ACTOR_ID,
        "actor@example.com",
        name="Actor",
        roles=("DOCUMENT_CONTROL_ADMIN",),
    )
    _ensure_user(db, REVIEWER, "reviewer-a@example.com", name="Reviewer A")
    _ensure_user(db, REVIEWER_B, "reviewer-b@example.com", name="Reviewer B")
    _ensure_user(db, APPROVER, "approver@example.com", name="Approver")
    doc = create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=f"NTF-{uuid.uuid4().hex[:8]}",
            title="Notification Target",
            department_id=qual.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            due_next=dt.date(2028, 12, 30),
            document_owner="Owner Name",
            sharepoint_url="https://contoso.sharepoint.com/sites/docs/x",
            requires_secondary_approval=secondary,
        ),
        actor,
    )
    db.flush()
    return doc, actor


def _events(db: Session, code: str) -> list[NotificationEvent]:
    return list(
        db.scalars(
            select(NotificationEvent).where(NotificationEvent.event_type_code == code)
        )
    )


def _enable_workflow(db: Session, workflow_code: str, event_type_code: str) -> NotificationWorkflow:
    workflow = db.scalar(
        select(NotificationWorkflow).where(NotificationWorkflow.code == workflow_code)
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
        event_type_code=event_type_code,
    )
    update_workflow(
        db,
        workflow.id,
        actor=actor,
        display_name=None,
        enabled=True,
        delivery_timing_code=None,
        schedule_config_json=None,
        recipient_rules=None,
    )
    db.flush()
    assert has_enabled_workflow(db, event_type_code)
    return workflow


@requires_postgres
def test_review_assignment_publishes_event_without_outbox_when_disabled(
    db_session: Session,
) -> None:
    doc, actor = _document(db_session)
    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        actor,
    )
    db_session.flush()
    events = _events(db_session, document_notifications.EVENT_REVIEW_ASSIGNED)
    assert len(events) == 1
    assert events[0].entity_id == str(review.id)
    assert events[0].payload_json["document.number"] == doc.document_number
    assert events[0].payload_json["assigned_user_id"] == REVIEWER
    assert "general_findings" not in events[0].payload_json
    assert "proposed_change" not in events[0].payload_json
    outbox = db_session.scalars(
        select(NotificationOutbox).where(
            NotificationOutbox.notification_event_id == events[0].id
        )
    ).all()
    assert outbox == []


@requires_postgres
def test_reassign_changes_required_signoff_approval_and_completion_events(
    db_session: Session,
) -> None:
    doc, actor = _document(db_session, secondary=True)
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
    reassigned = reassign(
        db_session,
        review.id,
        DocumentReviewReassign(
            version=started.version, assigned_reviewer_user_id=REVIEWER_B
        ),
        actor,
    )
    assert len(_events(db_session, document_notifications.EVENT_REVIEW_REASSIGNED)) == 1

    reviewer_b = Actor(REVIEWER_B, actor.now)
    changed = add_action(
        db_session,
        review.id,
        DocumentReviewActionCreate(
            version=reassigned.version,
            description="Clarify section 4",
        ),
        reviewer_b,
    )
    assert changed.status == "changes_required"
    assert len(_events(db_session, document_notifications.EVENT_CHANGES_REQUIRED)) == 1

    # Second required-change while already in changes_required must not notify again.
    again = add_action(
        db_session,
        review.id,
        DocumentReviewActionCreate(
            version=changed.version,
            description="Clarify section 5",
        ),
        reviewer_b,
    )
    assert again.status == "changes_required"
    assert len(_events(db_session, document_notifications.EVENT_CHANGES_REQUIRED)) == 1

    current = again
    for action in list(current.actions):
        if action.status != "open":
            continue
        current = resolve_action(
            db_session,
            review.id,
            action.id,
            DocumentReviewActionResolve(
                version=current.version, resolution_notes="Updated wording."
            ),
            reviewer_b,
        )

    ready = prepare_signoff(
        db_session,
        review.id,
        DocumentReviewVersioned(version=current.version),
        reviewer_b,
    )
    assert ready.status == "ready_for_signoff"
    assert len(_events(db_session, document_notifications.EVENT_READY_FOR_SIGNOFF)) == 1

    pending = sign_off(
        db_session,
        review.id,
        DocumentReviewSignOff(
            version=ready.version,
            revision=doc.revision,
            revision_acknowledged=True,
        ),
        reviewer_b,
    )
    assert pending.status == "pending_approval"
    assert len(_events(db_session, document_notifications.EVENT_APPROVAL_REQUESTED)) == 1

    completed = approve(
        db_session,
        review.id,
        DocumentReviewApprove(version=pending.version),
        Actor(APPROVER, actor.now),
    )
    assert completed.status == "completed"
    assert len(_events(db_session, document_notifications.EVENT_REVIEW_COMPLETED)) == 1


@requires_postgres
def test_document_archive_publishes_event(db_session: Session) -> None:
    doc, actor = _document(db_session)
    archived = archive_controlled_document(
        db_session,
        doc.id,
        ControlledDocumentArchive(version=doc.version, reason="Superseded by revision 2"),
        actor,
    )
    assert archived.status == "archived"
    events = _events(db_session, document_notifications.EVENT_DOCUMENT_ARCHIVED)
    assert len(events) == 1
    assert events[0].payload_json["document.number"] == doc.document_number
    assert events[0].entity_id == str(doc.id)


@requires_postgres
def test_assigned_user_recipient_strategy_and_enabled_workflow_outbox(
    db_session: Session,
) -> None:
    workflow = _enable_workflow(
        db_session,
        "document_control.review.assigned.reviewer",
        document_notifications.EVENT_REVIEW_ASSIGNED,
    )
    doc, actor = _document(db_session)
    create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        actor,
    )
    db_session.flush()
    events = _events(db_session, document_notifications.EVENT_REVIEW_ASSIGNED)
    assert len(events) == 1
    rows = db_session.scalars(
        select(NotificationOutbox).where(
            NotificationOutbox.notification_event_id == events[0].id
        )
    ).all()
    assert len(rows) == 1
    assert rows[0].status == "pending"
    assert rows[0].workflow_id == workflow.id

    rules = list(
        db_session.scalars(
            select(WorkflowRecipientRule).where(
                WorkflowRecipientRule.workflow_id == workflow.id
            )
        )
    )
    to_list, _, _ = resolve_recipients(
        db_session,
        rules,
        payload=events[0].payload_json,
    )
    assert [r.email for r in to_list] == ["reviewer-a@example.com"]


@requires_postgres
def test_specific_role_recipient_strategy_for_admins(db_session: Session) -> None:
    _ensure_user(
        db_session,
        "00000000-0000-4000-8000-000000000099",
        "dc-admin@example.com",
        name="DC Admin",
        roles=("DOCUMENT_CONTROL_ADMIN",),
    )
    workflow = db_session.scalar(
        select(NotificationWorkflow).where(
            NotificationWorkflow.code == "document_control.review.approval_requested.admins"
        )
    )
    assert workflow is not None
    rules = list(
        db_session.scalars(
            select(WorkflowRecipientRule).where(
                WorkflowRecipientRule.workflow_id == workflow.id
            )
        )
    )
    assert rules and rules[0].strategy_code == "specific_role"
    to_list, _, _ = resolve_recipients(
        db_session,
        rules,
        payload={"document.number": "QMS-001"},
    )
    assert "dc-admin@example.com" in {r.email for r in to_list}


@requires_postgres
def test_idempotent_publish_and_transaction_rollback(db_session: Session) -> None:
    doc, actor = _document(db_session)
    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        actor,
    )
    db_session.flush()
    key = f"{document_notifications.EVENT_REVIEW_ASSIGNED}:{review.id}:v{review.version}"
    first = publish_notification_event(
        db_session,
        event_type_code=document_notifications.EVENT_REVIEW_ASSIGNED,
        entity_type=document_notifications.ENTITY_REVIEW,
        entity_id=str(review.id),
        entity_reference=doc.document_number,
        payload={"document.number": doc.document_number},
        actor_user_id=None,
        idempotency_key=key,
    )
    second = publish_notification_event(
        db_session,
        event_type_code=document_notifications.EVENT_REVIEW_ASSIGNED,
        entity_type=document_notifications.ENTITY_REVIEW,
        entity_id=str(review.id),
        entity_reference=doc.document_number,
        payload={"document.number": "CHANGED"},
        actor_user_id=None,
        idempotency_key=key,
    )
    assert first is not None and second is not None
    assert first.id == second.id
    assert first.payload_json["document.number"] == doc.document_number

    nested = db_session.begin_nested()
    archive_controlled_document(
        db_session,
        doc.id,
        ControlledDocumentArchive(version=doc.version, reason="Rollback this archive"),
        actor,
    )
    assert _events(db_session, document_notifications.EVENT_DOCUMENT_ARCHIVED)
    nested.rollback()
    db_session.expire_all()
    assert _events(db_session, document_notifications.EVENT_DOCUMENT_ARCHIVED) == []


@requires_postgres
def test_seeded_document_control_workflows_default_disabled(db_session: Session) -> None:
    rows = db_session.scalars(
        select(NotificationWorkflow).where(
            NotificationWorkflow.event_type_code.like("document_control.%")
        )
    ).all()
    # DOCCTRL-070 lifecycle (7) + DOCCTRL-080 reminders (4).
    assert len(rows) == 11
    assert all(not row.enabled for row in rows)
    for code in DOCCTRL_EVENTS:
        assert not has_enabled_workflow(db_session, code)
