"""Employee review rounds inside one document review cycle.

Reuses DOCCTRL-086 roster groups and frozen employee assignment rows. A
follow-up round copies or replaces assignees without rewriting the earlier
round. Packets are rendered for the browser print dialog. This module does
not import employee rosters and does not modify SharePoint documents.
"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.recorder import AuditChange, record_changes
from app.documents import assignment_notifications, assignment_service
from app.documents.assignment_notifications import AssignmentNotifyError
from app.documents.assignment_selection import SelectionRuleError
from app.documents.assignment_service import AssignmentRuleError
from app.documents.models import DocumentReview, DocumentReviewAction, DocumentReviewRound
from app.documents.schemas import (
    ConfirmReviewAssignmentsIn,
    ConfirmReviewAssignmentsOut,
    ReviewRoundAssignees,
    ReviewRoundCreate,
    ReviewRoundFollowUp,
)
from app.documents.service import Actor
from app.safety.site_calendar import site_today

REVIEW_ENTITY = "documents.document_review"


def _validate_dates(assignment_date: dt.date, due_date: dt.date) -> None:
    if due_date < assignment_date:
        raise AssignmentRuleError(
            "due_date_before_assignment",
            "The review round due date cannot be earlier than the assignment date.",
            field="dueDate",
        )


def _require_mutable(review: DocumentReview) -> None:
    if review.status == "completed":
        raise AssignmentRuleError(
            "review_completed",
            "Completed reviews cannot receive a new review round.",
        )
    if review.status == "pending_approval":
        raise AssignmentRuleError(
            "review_pending_approval",
            "Finish secondary approval before assigning another review round.",
        )


def _audit_review(
    db: Session,
    *,
    actor: Actor,
    review: DocumentReview,
    old_value: dict[str, object],
    new_value: dict[str, object],
) -> None:
    if old_value == new_value:
        return
    record_changes(
        db,
        actor_id=actor.actor_id,
        change_set_id=uuid.uuid4(),
        occurred_at=actor.now,
        changes=[
            AuditChange(
                action="update",
                entity_type=REVIEW_ENTITY,
                entity_key=f"controlled-documents/{review.document_id}/reviews/{review.id}",
                old_value=old_value,
                new_value=new_value,
            )
        ],
    )


def _review_feedback(review: DocumentReview) -> dict[str, object]:
    return {
        "status": review.status,
        "general_findings": review.general_findings,
        "operator_feedback_summary": review.operator_feedback_summary,
        "additional_notes": review.additional_notes,
        "reviewer_notes": review.reviewer_notes,
    }


def _open_action_count(db: Session, review_id: int) -> tuple[int, int]:
    rows = db.execute(
        select(DocumentReviewAction.status, func.count())
        .where(DocumentReviewAction.review_id == review_id)
        .group_by(DocumentReviewAction.status)
    ).all()
    counts = {status: int(count) for status, count in rows}
    total = sum(counts.values())
    return counts.get("open", 0), total


def _require_assignees(db: Session, round_id: int) -> None:
    if assignment_service.round_employee_count(db, round_id) < 1:
        raise AssignmentRuleError(
            "assignees_required",
            "Select at least one employee, or a group/filter with active members.",
            field="employeeIds",
        )


def _maybe_notify(
    db: Session,
    *,
    review_id: int,
    round_id: int,
    notify: bool,
    actor: Actor,
) -> None:
    if not notify:
        return
    try:
        assignment_notifications.confirm_assignments_and_notify(
            db,
            review_id=review_id,
            round_id=round_id,
            confirm=True,
            actor=actor,
        )
    except AssignmentNotifyError as error:
        raise AssignmentRuleError(error.error, error.message) from error


def _apply_body_selection(
    db: Session,
    *,
    review_id: int,
    round_row: DocumentReviewRound,
    body: object,
    actor: Actor,
):
    try:
        return assignment_service.apply_selection_to_round(
            db,
            review_id=review_id,
            round_row=round_row,
            selection=assignment_service.selection_from_body(body),
            actor=actor,
        )
    except SelectionRuleError as error:
        raise AssignmentRuleError(error.error, error.message, field=error.field) from error


def create_round(
    db: Session,
    review_id: int,
    body: ReviewRoundCreate,
    actor: Actor,
    *,
    lock_review,
) -> None:
    review = lock_review(db, review_id, body.version, actor)
    _require_mutable(review)
    if assignment_service.open_round(db, review.id, lock=True) is not None:
        raise AssignmentRuleError(
            "round_already_open",
            "Add reviewers to the open round, or start a follow-up after changes are complete.",
        )
    existing = db.scalar(
        select(func.count())
        .select_from(DocumentReviewRound)
        .where(DocumentReviewRound.review_id == review.id)
    )
    if existing:
        raise AssignmentRuleError(
            "follow_up_required",
            "Start a follow-up review round to assign another pass.",
        )
    if not assignment_service.body_has_assignees(body):
        raise AssignmentRuleError(
            "assignees_required",
            "Select individuals, groups, shifts, or functions.",
            field="groupIds",
        )
    _validate_dates(body.assignment_date, body.due_date)
    try:
        round_row = assignment_service.insert_round(
            db,
            review=review,
            actor=actor,
            kind="initial",
            assignment_date=body.assignment_date,
            due_date=body.due_date,
            reused_from_round_id=None,
        )
        _apply_body_selection(
            db,
            review_id=review.id,
            round_row=round_row,
            body=body,
            actor=actor,
        )
        assignment_service.sync_open_round_feedback(db, review, actor)
        _require_assignees(db, round_row.id)
        db.flush()
        _maybe_notify(
            db,
            review_id=review.id,
            round_id=round_row.id,
            notify=bool(getattr(body, "notify", True)),
            actor=actor,
        )
    except IntegrityError as error:
        detail = str(getattr(error, "orig", error)).lower()
        if "one_open" not in detail:
            raise
        raise AssignmentRuleError(
            "round_already_open",
            "This review already has an open review round.",
        ) from error


def add_assignees(
    db: Session,
    review_id: int,
    body: ReviewRoundAssignees,
    actor: Actor,
    *,
    lock_review,
) -> None:
    review = lock_review(db, review_id, body.version, actor)
    _require_mutable(review)
    if not assignment_service.body_has_assignees(body):
        raise AssignmentRuleError(
            "assignees_required",
            "Select individuals, groups, shifts, or functions.",
            field="groupIds",
        )
    round_row = assignment_service.open_round(db, review.id, lock=True)
    if round_row is None:
        raise AssignmentRuleError(
            "round_required",
            "Assign a review round before adding reviewers.",
        )
    _apply_body_selection(
        db,
        review_id=review.id,
        round_row=round_row,
        body=body,
        actor=actor,
    )
    _require_assignees(db, round_row.id)
    db.flush()
    _maybe_notify(
        db,
        review_id=review.id,
        round_id=round_row.id,
        notify=bool(getattr(body, "notify", True)),
        actor=actor,
    )


def start_follow_up(
    db: Session,
    review_id: int,
    body: ReviewRoundFollowUp,
    actor: Actor,
    *,
    lock_review,
) -> None:
    review = lock_review(db, review_id, body.version, actor)
    _require_mutable(review)
    if review.status not in {"in_review", "changes_required", "ready_for_signoff"}:
        raise AssignmentRuleError(
            "follow_up_not_ready",
            "Start the review and finish required document changes before a follow-up round.",
        )
    open_actions, action_count = _open_action_count(db, review.id)
    if open_actions > 0:
        raise AssignmentRuleError(
            "open_actions_block_follow_up",
            "Resolve every required document change before starting a follow-up review round.",
        )
    if action_count < 1:
        raise AssignmentRuleError(
            "changes_not_completed",
            "A follow-up review round is available after required document changes are completed.",
        )
    previous = db.scalar(
        select(DocumentReviewRound)
        .where(DocumentReviewRound.review_id == review.id)
        .order_by(DocumentReviewRound.round_number.desc())
        .limit(1)
        .with_for_update()
    )
    if previous is None:
        raise AssignmentRuleError(
            "round_required",
            "Assign the original review round before starting a follow-up.",
        )
    if body.reuse_previous and assignment_service.body_has_assignees(body):
        raise AssignmentRuleError(
            "reuse_or_selection",
            "Reuse the previous assignment or select new reviewers.",
            field="reusePrevious",
        )
    if not body.reuse_previous and not assignment_service.body_has_assignees(body):
        raise AssignmentRuleError(
            "assignees_required",
            "Select individuals, groups, shifts, or functions for the follow-up round.",
            field="groupIds",
        )
    _validate_dates(body.assignment_date, body.due_date)
    before = _review_feedback(review)
    try:
        closed = assignment_service.close_open_round(db, review, actor)
        if closed is not None:
            review.general_findings = None
            review.operator_feedback_summary = None
            review.additional_notes = None
            review.reviewer_notes = None
        if review.status == "ready_for_signoff":
            review.status = "in_review"
        round_row = assignment_service.insert_round(
            db,
            review=review,
            actor=actor,
            kind="follow_up",
            assignment_date=body.assignment_date,
            due_date=body.due_date,
            reused_from_round_id=previous.id if body.reuse_previous else None,
        )
        if body.reuse_previous:
            copied = assignment_service.copy_round_assignments(
                db,
                source=previous,
                target=round_row,
                actor=actor,
            )
            if copied < 1:
                raise AssignmentRuleError(
                    "previous_assignment_empty",
                    "The previous review round has no employees to reuse.",
                )
        else:
            _apply_body_selection(
                db,
                review_id=review.id,
                round_row=round_row,
                body=body,
                actor=actor,
            )
            _require_assignees(db, round_row.id)
        _audit_review(
            db,
            actor=actor,
            review=review,
            old_value=before,
            new_value=_review_feedback(review),
        )
        assignment_service.sync_open_round_feedback(db, review, actor)
        db.flush()
        _maybe_notify(
            db,
            review_id=review.id,
            round_id=round_row.id,
            notify=bool(getattr(body, "notify", True)),
            actor=actor,
        )
    except IntegrityError as error:
        detail = str(getattr(error, "orig", error)).lower()
        if "one_open" not in detail:
            raise
        raise AssignmentRuleError(
            "round_already_open",
            "This review already has an open review round.",
        ) from error


def confirm_review_assignments(
    db: Session,
    review_id: int,
    body: ConfirmReviewAssignmentsIn,
    actor: Actor,
    *,
    lock_review,
) -> ConfirmReviewAssignmentsOut:
    """Confirm roster selection onto the open (or new initial) round and notify."""
    if not body.confirm:
        raise AssignmentRuleError(
            "confirmation_required",
            "Confirm review assignments before continuing.",
            field="confirm",
        )
    review = lock_review(db, review_id, body.version, actor)
    _require_mutable(review)
    if not assignment_service.body_has_assignees(body):
        raise AssignmentRuleError(
            "assignees_required",
            "Select individuals, groups, shifts, or functions.",
            field="employeeIds",
        )

    today = site_today(actor.now)
    assignment_date = body.assignment_date or today
    due_date = body.due_date or review.due_date
    _validate_dates(assignment_date, due_date)

    round_row = assignment_service.open_round(db, review.id, lock=True)
    created_round = False
    if round_row is None:
        existing = db.scalar(
            select(func.count())
            .select_from(DocumentReviewRound)
            .where(DocumentReviewRound.review_id == review.id)
        )
        if existing:
            raise AssignmentRuleError(
                "follow_up_required",
                "Start a follow-up review round to assign reviewers again.",
            )
        round_row = assignment_service.insert_round(
            db,
            review=review,
            actor=actor,
            kind="initial",
            assignment_date=assignment_date,
            due_date=due_date,
            reused_from_round_id=None,
        )
        created_round = True
    elif body.assignment_date or body.due_date:
        # Keep open-round dates aligned when the confirm dialog supplies them.
        round_row.assignment_date = assignment_date
        round_row.due_date = due_date
        round_row.updated_at = actor.now
        round_row.updated_by = actor.actor_id

    resolved = _apply_body_selection(
        db,
        review_id=review.id,
        round_row=round_row,
        body=body,
        actor=actor,
    )
    assignment_service.sync_open_round_feedback(db, review, actor)
    _require_assignees(db, round_row.id)
    db.flush()

    notification = None
    if body.notify:
        try:
            notification = assignment_notifications.confirm_assignments_and_notify(
                db,
                review_id=review.id,
                round_id=round_row.id,
                confirm=True,
                actor=actor,
            )
        except AssignmentNotifyError as error:
            raise AssignmentRuleError(error.error, error.message) from error

    _ = created_round
    return ConfirmReviewAssignmentsOut(
        review_id=review.id,
        round_id=round_row.id,
        round_number=round_row.round_number,
        assigned_count=len(resolved.employees),
        selection_labels=resolved.selection_labels,
        notification=notification,
    )
