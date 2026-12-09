"""Publish Document Control lifecycle events into the shared notifications outbox.

Never calls Resend. Events are written on the caller's SQLAlchemy session so a
business rollback also rolls back notification publication.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth.models import User
from app.core.config import get_settings
from app.documents.models import ControlledDocument, DocumentReview
from app.documents.reference import DOCUMENT_TYPES, REVIEW_STATUSES
from app.documents.service import Actor
from app.notifications.publisher import publish_notification_event

ENTITY_REVIEW = "documents.document_review"
ENTITY_DOCUMENT = "documents.controlled_document"

EVENT_REVIEW_ASSIGNED = "document_control.review.assigned"
EVENT_REVIEW_REASSIGNED = "document_control.review.reassigned"
EVENT_CHANGES_REQUIRED = "document_control.review.changes_required"
EVENT_READY_FOR_SIGNOFF = "document_control.review.ready_for_signoff"
EVENT_APPROVAL_REQUESTED = "document_control.review.approval_requested"
EVENT_REVIEW_COMPLETED = "document_control.review.completed"
EVENT_DOCUMENT_ARCHIVED = "document_control.document.archived"


def _actor_user_id(db: Session, actor: Actor) -> uuid.UUID | None:
    """Return a users.id FK only when the actor is a real platform user.

    Document Control actors may be UUID-shaped fixtures or system strings;
    notification_events.actor_user_id must never reference a missing user.
    """
    try:
        user_id = uuid.UUID(str(actor.actor_id))
    except ValueError:
        return None
    if db.get(User, user_id) is None:
        return None
    return user_id


def _base_url() -> str:
    settings = get_settings()
    return (settings.app_public_url or "").rstrip("/")


def _load_document(db: Session, document_id: int) -> ControlledDocument | None:
    return db.scalar(
        select(ControlledDocument)
        .options(
            joinedload(ControlledDocument.department),
            joinedload(ControlledDocument.classification),
        )
        .where(ControlledDocument.id == document_id)
    )


def _reviewer_name(db: Session, reviewer_user_id: str) -> str:
    try:
        user_id = uuid.UUID(reviewer_user_id)
    except ValueError:
        return ""
    user = db.get(User, user_id)
    if user is None:
        return ""
    return user.name


def build_review_payload(
    db: Session,
    *,
    document: ControlledDocument,
    review: DocumentReview,
) -> dict[str, Any]:
    """Template + recipient payload. Never includes review notes or document body."""
    base = _base_url()
    review_path = f"/documents/reviews/{review.id}"
    review_url = f"{base}{review_path}" if base else review_path
    document_url = f"{base}/documents/register" if base else "/documents/register"
    department_name = document.department.name if document.department is not None else ""
    type_label = DOCUMENT_TYPES.get(document.document_type, document.document_type)
    status_label = REVIEW_STATUSES.get(review.status, review.status)
    assigned_name = _reviewer_name(db, review.assigned_reviewer_user_id)
    due = review.due_date.isoformat() if review.due_date is not None else ""
    return {
        # Recipient resolution (platform users only — never free-text emails).
        "assigned_user_id": review.assigned_reviewer_user_id,
        "assigned_name": assigned_name,
        "owner_name": document.document_owner,
        # Template variables (dotted keys).
        "document.number": document.document_number,
        "document.title": document.title,
        "document.department": department_name,
        "document.type": type_label,
        "document.owner": document.document_owner,
        "review.due_date": due,
        "review.status": status_label,
        "review.url": review_url,
        "assigned_reviewer.name": assigned_name,
        "entity.reference": document.document_number,
        "entity.url": review_url or document_url,
    }


def build_document_payload(db: Session, *, document: ControlledDocument) -> dict[str, Any]:
    base = _base_url()
    document_url = f"{base}/documents/register" if base else "/documents/register"
    department_name = document.department.name if document.department is not None else ""
    type_label = DOCUMENT_TYPES.get(document.document_type, document.document_type)
    return {
        "owner_name": document.document_owner,
        "document.number": document.document_number,
        "document.title": document.title,
        "document.department": department_name,
        "document.type": type_label,
        "document.owner": document.document_owner,
        "review.due_date": "",
        "review.status": "",
        "review.url": document_url,
        "assigned_reviewer.name": "",
        "entity.reference": document.document_number,
        "entity.url": document_url,
    }


def _publish(
    db: Session,
    *,
    event_type_code: str,
    entity_type: str,
    entity_id: str,
    entity_reference: str | None,
    payload: dict[str, Any],
    actor: Actor,
    idempotency_key: str,
    occurred_at: dt.datetime | None = None,
) -> None:
    publish_notification_event(
        db,
        event_type_code=event_type_code,
        entity_type=entity_type,
        entity_id=entity_id,
        entity_reference=entity_reference,
        payload=payload,
        actor_user_id=_actor_user_id(db, actor),
        idempotency_key=idempotency_key,
        occurred_at=occurred_at or actor.now,
    )


def notify_review_assigned(db: Session, *, review: DocumentReview, actor: Actor) -> None:
    document = _load_document(db, review.document_id)
    if document is None:
        return
    payload = build_review_payload(db, document=document, review=review)
    _publish(
        db,
        event_type_code=EVENT_REVIEW_ASSIGNED,
        entity_type=ENTITY_REVIEW,
        entity_id=str(review.id),
        entity_reference=document.document_number,
        payload=payload,
        actor=actor,
        idempotency_key=f"{EVENT_REVIEW_ASSIGNED}:{review.id}:v{review.version}",
    )


def notify_review_reassigned(db: Session, *, review: DocumentReview, actor: Actor) -> None:
    document = _load_document(db, review.document_id)
    if document is None:
        return
    payload = build_review_payload(db, document=document, review=review)
    _publish(
        db,
        event_type_code=EVENT_REVIEW_REASSIGNED,
        entity_type=ENTITY_REVIEW,
        entity_id=str(review.id),
        entity_reference=document.document_number,
        payload=payload,
        actor=actor,
        idempotency_key=(
            f"{EVENT_REVIEW_REASSIGNED}:{review.id}:v{review.version}:"
            f"{review.assigned_reviewer_user_id}"
        ),
    )


def notify_changes_required(db: Session, *, review: DocumentReview, actor: Actor) -> None:
    document = _load_document(db, review.document_id)
    if document is None:
        return
    payload = build_review_payload(db, document=document, review=review)
    _publish(
        db,
        event_type_code=EVENT_CHANGES_REQUIRED,
        entity_type=ENTITY_REVIEW,
        entity_id=str(review.id),
        entity_reference=document.document_number,
        payload=payload,
        actor=actor,
        idempotency_key=f"{EVENT_CHANGES_REQUIRED}:{review.id}:v{review.version}",
    )


def notify_ready_for_signoff(db: Session, *, review: DocumentReview, actor: Actor) -> None:
    document = _load_document(db, review.document_id)
    if document is None:
        return
    payload = build_review_payload(db, document=document, review=review)
    _publish(
        db,
        event_type_code=EVENT_READY_FOR_SIGNOFF,
        entity_type=ENTITY_REVIEW,
        entity_id=str(review.id),
        entity_reference=document.document_number,
        payload=payload,
        actor=actor,
        idempotency_key=f"{EVENT_READY_FOR_SIGNOFF}:{review.id}:v{review.version}",
    )


def notify_approval_requested(db: Session, *, review: DocumentReview, actor: Actor) -> None:
    document = _load_document(db, review.document_id)
    if document is None:
        return
    payload = build_review_payload(db, document=document, review=review)
    _publish(
        db,
        event_type_code=EVENT_APPROVAL_REQUESTED,
        entity_type=ENTITY_REVIEW,
        entity_id=str(review.id),
        entity_reference=document.document_number,
        payload=payload,
        actor=actor,
        idempotency_key=f"{EVENT_APPROVAL_REQUESTED}:{review.id}:v{review.version}",
    )


def notify_review_completed(db: Session, *, review: DocumentReview, actor: Actor) -> None:
    document = _load_document(db, review.document_id)
    if document is None:
        return
    payload = build_review_payload(db, document=document, review=review)
    _publish(
        db,
        event_type_code=EVENT_REVIEW_COMPLETED,
        entity_type=ENTITY_REVIEW,
        entity_id=str(review.id),
        entity_reference=document.document_number,
        payload=payload,
        actor=actor,
        idempotency_key=f"{EVENT_REVIEW_COMPLETED}:{review.id}:v{review.version}",
    )


def notify_document_archived(db: Session, *, document: ControlledDocument, actor: Actor) -> None:
    loaded = _load_document(db, document.id) or document
    payload = build_document_payload(db, document=loaded)
    _publish(
        db,
        event_type_code=EVENT_DOCUMENT_ARCHIVED,
        entity_type=ENTITY_DOCUMENT,
        entity_id=str(document.id),
        entity_reference=document.document_number,
        payload=payload,
        actor=actor,
        idempotency_key=f"{EVENT_DOCUMENT_ARCHIVED}:{document.id}:v{document.version}",
    )
