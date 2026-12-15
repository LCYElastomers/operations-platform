"""Queue SOP assignment notifications for roster employees (outbox only).

Never calls Resend. Workflow stays disabled until Email Admin publishes/enables it.
Email delivery is not review completion.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth.models import User
from app.core.config import get_settings
from app.documents.email_generation import notification_email_eligible
from app.documents.email_util import normalize_email
from app.documents.models import (
    ControlledDocument,
    DocumentReview,
    DocumentReviewRound,
    ReviewEmployee,
    ReviewEmployeeAssignment,
)
from app.documents.operatorhub_source import sharepoint_url_is_https
from app.documents.reference import (
    ASSIGNMENT_NOTIFICATION_STATUSES,
    DOCUMENT_TYPES,
    REVIEW_STATUSES,
)
from app.documents.schemas import (
    AssignmentNotifyRecipientOut,
    ConfirmAssignmentsNotifyOut,
)
from app.documents.service import Actor
from app.notifications.publisher import has_enabled_workflow, publish_notification_event

EVENT_SOP_ASSIGNMENT_NOTIFIED = "document_control.sop_assignment.notified"
ENTITY_ASSIGNMENT = "documents.review_employee_assignment"

DEFAULT_INSTRUCTIONS = (
    "Please open the controlled SharePoint document, review the SOP, and submit "
    "feedback through the process your supervisor provided. Employees without "
    "SharePoint access should use the printable review packet."
)


class AssignmentNotifyError(ValueError):
    def __init__(self, error: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.status_code = status_code


def _actor_user_id(db: Session, actor: Actor) -> uuid.UUID | None:
    try:
        user_id = uuid.UUID(str(actor.actor_id))
    except ValueError:
        return None
    if db.get(User, user_id) is None:
        return None
    return user_id


def _reviewer_name(db: Session, reviewer_user_id: str) -> str:
    try:
        user_id = uuid.UUID(reviewer_user_id)
    except ValueError:
        return ""
    user = db.get(User, user_id)
    return user.name if user is not None else ""


def _base_url() -> str:
    return (get_settings().app_public_url or "").rstrip("/")


def _load_review(db: Session, review_id: int) -> DocumentReview:
    review = db.scalar(
        select(DocumentReview)
        .options(joinedload(DocumentReview.document).joinedload(ControlledDocument.department))
        .where(DocumentReview.id == review_id)
    )
    if review is None:
        raise AssignmentNotifyError("review_not_found", "Review not found.", status_code=404)
    return review


def _resolve_round(
    db: Session, review: DocumentReview, round_id: int | None
) -> DocumentReviewRound:
    if round_id is not None:
        review_round = db.scalar(
            select(DocumentReviewRound).where(
                DocumentReviewRound.id == round_id,
                DocumentReviewRound.review_id == review.id,
            )
        )
        if review_round is None:
            raise AssignmentNotifyError(
                "round_not_found", "Review round not found.", status_code=404
            )
        return review_round
    review_round = db.scalar(
        select(DocumentReviewRound)
        .where(
            DocumentReviewRound.review_id == review.id,
            DocumentReviewRound.status == "open",
        )
        .order_by(DocumentReviewRound.round_number.desc())
    )
    if review_round is None:
        raise AssignmentNotifyError(
            "round_not_found",
            "No open review round is available to confirm.",
            status_code=409,
        )
    return review_round


def _build_payload(
    *,
    db: Session,
    document: ControlledDocument,
    review: DocumentReview,
    review_round: DocumentReviewRound,
    assignment: ReviewEmployeeAssignment,
    email: str,
    actor: Actor,
) -> dict[str, Any]:
    base = _base_url()
    review_path = f"/documents/reviews/{review.id}"
    review_url = f"{base}{review_path}" if base else review_path
    sharepoint = (document.sharepoint_url or "").strip()
    return {
        "assigned_email": email,
        "assigned_name": assignment.full_name,
        "owner_name": document.document_owner,
        "document.number": document.document_number,
        "document.title": document.title,
        "document.department": (
            document.department.name if document.department is not None else ""
        ),
        "document.type": DOCUMENT_TYPES.get(document.document_type, document.document_type),
        "document.owner": document.document_owner,
        "document.sharepoint_url": sharepoint,
        "review.due_date": review_round.due_date.isoformat(),
        "review.status": REVIEW_STATUSES.get(review.status, review.status),
        "review.url": review_url,
        "review.round_number": str(review_round.round_number),
        "review.assignment_date": review_round.assignment_date.isoformat(),
        "assigned_employee.name": assignment.full_name,
        "assigned_reviewer.name": _reviewer_name(db, review.assigned_reviewer_user_id),
        "assignment.instructions": DEFAULT_INSTRUCTIONS,
        "entity.reference": document.document_number,
        "entity.url": sharepoint or review_url,
        "event.occurred_at": actor.now.isoformat(),
    }


def _process_assignment(
    db: Session,
    *,
    document: ControlledDocument,
    review: DocumentReview,
    review_round: DocumentReviewRound,
    assignment: ReviewEmployeeAssignment,
    employee: ReviewEmployee | None,
    sharepoint_valid: bool,
    workflow_enabled: bool,
    actor: Actor,
    force: bool = False,
) -> AssignmentNotifyRecipientOut:
    live_email = employee.email if employee is not None else None
    try:
        email = normalize_email(live_email)
    except ValueError:
        email = None

    if employee is not None and not employee.active:
        assignment.notification_status = "skipped_inactive"
        assignment.notification_error = "Employee is inactive on the roster."
        assignment.notified_email = None
        assignment.notified_at = None
        assignment.updated_at = actor.now
        assignment.updated_by = actor.actor_id
        return AssignmentNotifyRecipientOut(
            assignment_id=assignment.id,
            employee_id=assignment.employee_id,
            full_name=assignment.full_name,
            email=email,
            shift=assignment.shift,
            functional_area=assignment.functional_area,
            outcome="skipped_inactive",
            outcome_label=ASSIGNMENT_NOTIFICATION_STATUSES["skipped_inactive"],
            detail=assignment.notification_error,
        )

    if not email:
        assignment.notification_status = "skipped_no_email"
        assignment.notification_error = "No valid email on the roster employee."
        assignment.notified_email = None
        assignment.notified_at = None
        assignment.updated_at = actor.now
        assignment.updated_by = actor.actor_id
        return AssignmentNotifyRecipientOut(
            assignment_id=assignment.id,
            employee_id=assignment.employee_id,
            full_name=assignment.full_name,
            email=None,
            shift=assignment.shift,
            functional_area=assignment.functional_area,
            outcome="skipped_no_email",
            outcome_label=ASSIGNMENT_NOTIFICATION_STATUSES["skipped_no_email"],
            detail=assignment.notification_error,
        )

    verified = bool(employee.email_verified) if employee is not None else False
    origin = employee.email_origin if employee is not None else None
    if not notification_email_eligible(
        email=email, email_origin=origin, email_verified=verified
    ):
        assignment.notification_status = "skipped_unverified_email"
        assignment.notification_error = (
            "Generated email is unverified; confirm the mailbox before notifying."
        )
        assignment.notified_email = email
        assignment.notified_at = None
        assignment.updated_at = actor.now
        assignment.updated_by = actor.actor_id
        return AssignmentNotifyRecipientOut(
            assignment_id=assignment.id,
            employee_id=assignment.employee_id,
            full_name=assignment.full_name,
            email=email,
            shift=assignment.shift,
            functional_area=assignment.functional_area,
            outcome="skipped_unverified_email",
            outcome_label=ASSIGNMENT_NOTIFICATION_STATUSES["skipped_unverified_email"],
            detail=assignment.notification_error,
        )

    if not sharepoint_valid:
        assignment.notification_status = "skipped_invalid_link"
        assignment.notification_error = (
            "Controlled document SharePoint URL must be an approved HTTPS link."
        )
        assignment.notified_email = email
        assignment.notified_at = None
        assignment.updated_at = actor.now
        assignment.updated_by = actor.actor_id
        return AssignmentNotifyRecipientOut(
            assignment_id=assignment.id,
            employee_id=assignment.employee_id,
            full_name=assignment.full_name,
            email=email,
            shift=assignment.shift,
            functional_area=assignment.functional_area,
            outcome="skipped_invalid_link",
            outcome_label=ASSIGNMENT_NOTIFICATION_STATUSES["skipped_invalid_link"],
            detail=assignment.notification_error,
        )

    if not force and assignment.notification_status in {"queued", "notified"}:
        if assignment.notified_email == email:
            return AssignmentNotifyRecipientOut(
                assignment_id=assignment.id,
                employee_id=assignment.employee_id,
                full_name=assignment.full_name,
                email=email,
                shift=assignment.shift,
                functional_area=assignment.functional_area,
                outcome="already_queued",
                outcome_label="Already queued",
                detail="Already queued or notified for this assignment.",
            )

    payload = _build_payload(
        db=db,
        document=document,
        review=review,
        review_round=review_round,
        assignment=assignment,
        email=email,
        actor=actor,
    )
    # Resend uses a distinct idempotency suffix so failed rows can retry.
    suffix = "resend" if force else "confirm"
    try:
        publish_notification_event(
            db,
            event_type_code=EVENT_SOP_ASSIGNMENT_NOTIFIED,
            entity_type=ENTITY_ASSIGNMENT,
            entity_id=str(assignment.id),
            entity_reference=document.document_number,
            payload=payload,
            actor_user_id=_actor_user_id(db, actor),
            idempotency_key=(
                f"{EVENT_SOP_ASSIGNMENT_NOTIFIED}:{assignment.id}:"
                f"r{review_round.round_number}:{email}:{suffix}"
            ),
            occurred_at=actor.now,
        )
        assignment.notification_status = "queued"
        assignment.notified_email = email
        assignment.notified_at = actor.now
        assignment.notification_error = (
            None
            if workflow_enabled
            else "Event recorded; workflow disabled so no outbox row was created."
        )
        assignment.updated_at = actor.now
        assignment.updated_by = actor.actor_id
        return AssignmentNotifyRecipientOut(
            assignment_id=assignment.id,
            employee_id=assignment.employee_id,
            full_name=assignment.full_name,
            email=email,
            shift=assignment.shift,
            functional_area=assignment.functional_area,
            outcome="queued",
            outcome_label=ASSIGNMENT_NOTIFICATION_STATUSES["queued"],
            detail=assignment.notification_error,
        )
    except Exception as error:  # noqa: BLE001 — persist failure on the assignment row
        assignment.notification_status = "failed"
        assignment.notified_email = email
        assignment.notified_at = None
        assignment.notification_error = str(error)[:500]
        assignment.updated_at = actor.now
        assignment.updated_by = actor.actor_id
        return AssignmentNotifyRecipientOut(
            assignment_id=assignment.id,
            employee_id=assignment.employee_id,
            full_name=assignment.full_name,
            email=email,
            shift=assignment.shift,
            functional_area=assignment.functional_area,
            outcome="failed",
            outcome_label=ASSIGNMENT_NOTIFICATION_STATUSES["failed"],
            detail=assignment.notification_error,
        )


def confirm_assignments_and_notify(
    db: Session,
    *,
    review_id: int,
    round_id: int | None,
    confirm: bool,
    actor: Actor,
) -> ConfirmAssignmentsNotifyOut:
    if not confirm:
        raise AssignmentNotifyError(
            "confirmation_required",
            "Set confirm=true to queue assignment notifications.",
        )

    review = _load_review(db, review_id)
    document = review.document
    if document is None:
        document = db.get(ControlledDocument, review.document_id)
    if document is None:
        raise AssignmentNotifyError(
            "document_not_found", "Controlled document not found.", status_code=404
        )

    review_round = _resolve_round(db, review, round_id)
    sharepoint = (document.sharepoint_url or "").strip() or None
    sharepoint_valid = sharepoint_url_is_https(sharepoint)
    workflow_enabled = has_enabled_workflow(db, EVENT_SOP_ASSIGNMENT_NOTIFIED)

    assignments = list(
        db.scalars(
            select(ReviewEmployeeAssignment)
            .where(
                ReviewEmployeeAssignment.review_id == review.id,
                ReviewEmployeeAssignment.round_id == review_round.id,
            )
            .order_by(ReviewEmployeeAssignment.id)
        ).all()
    )
    employees = {
        row.id: row
        for row in db.scalars(
            select(ReviewEmployee).where(
                ReviewEmployee.id.in_([a.employee_id for a in assignments] or [0])
            )
        ).all()
    }

    recipients: list[AssignmentNotifyRecipientOut] = []
    queued = 0
    skipped = 0
    with_email = 0
    paper = 0
    unverified_generated = 0

    for assignment in assignments:
        employee = employees.get(assignment.employee_id)
        result = _process_assignment(
            db,
            document=document,
            review=review,
            review_round=review_round,
            assignment=assignment,
            employee=employee,
            sharepoint_valid=sharepoint_valid,
            workflow_enabled=workflow_enabled,
            actor=actor,
        )
        recipients.append(result)
        if result.email:
            with_email += 1
        if result.outcome == "skipped_no_email":
            paper += 1
        if result.outcome == "skipped_unverified_email":
            unverified_generated += 1
        if result.outcome == "queued":
            queued += 1
        else:
            skipped += 1

    db.flush()
    return ConfirmAssignmentsNotifyOut(
        review_id=review.id,
        round_id=review_round.id,
        round_number=review_round.round_number,
        selected_count=len(assignments),
        with_email_count=with_email,
        paper_distribution_count=paper,
        unverified_generated_count=unverified_generated,
        queued_count=queued,
        skipped_count=skipped,
        sharepoint_url=sharepoint,
        sharepoint_valid=sharepoint_valid,
        workflow_enabled=workflow_enabled,
        recipients=recipients,
    )


def resend_assignment_notification(
    db: Session,
    *,
    review_id: int,
    assignment_id: int,
    actor: Actor,
) -> AssignmentNotifyRecipientOut:
    assignment = db.get(ReviewEmployeeAssignment, assignment_id, with_for_update=True)
    if assignment is None or assignment.review_id != review_id:
        raise AssignmentNotifyError(
            "assignment_not_found", "Assignment not found.", status_code=404
        )
    if assignment.notification_status == "notified":
        raise AssignmentNotifyError(
            "already_notified",
            "This assignment was already notified. Duplicate sends are blocked.",
            status_code=409,
        )
    if assignment.notification_status not in {
        "failed",
        "skipped_invalid_link",
        "queued",
        "not_requested",
        "skipped_no_email",
    }:
        raise AssignmentNotifyError(
            "not_resendable",
            "Only failed or eligible skipped notifications can be resent.",
            status_code=409,
        )

    review = _load_review(db, review_id)
    document = review.document or db.get(ControlledDocument, review.document_id)
    if document is None:
        raise AssignmentNotifyError(
            "document_not_found", "Controlled document not found.", status_code=404
        )
    review_round = db.get(DocumentReviewRound, assignment.round_id)
    if review_round is None:
        raise AssignmentNotifyError("round_not_found", "Review round not found.", status_code=404)
    employee = db.get(ReviewEmployee, assignment.employee_id)
    sharepoint_valid = sharepoint_url_is_https(document.sharepoint_url)
    workflow_enabled = has_enabled_workflow(db, EVENT_SOP_ASSIGNMENT_NOTIFIED)
    result = _process_assignment(
        db,
        document=document,
        review=review,
        review_round=review_round,
        assignment=assignment,
        employee=employee,
        sharepoint_valid=sharepoint_valid,
        workflow_enabled=workflow_enabled,
        actor=actor,
        force=True,
    )
    db.flush()
    return result
