"""Controlled-document review lifecycle (DOCCTRL-040)."""

from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.audit.recorder import AuditChange, record_changes
from app.auth import people
from app.auth.models import Role, RolePermission, User, UserRole
from app.core.permissions import Permission
from app.documents import assignment_notifications, assignment_service, register_service
from app.documents import notifications as document_notifications
from app.documents.assignment_notifications import AssignmentNotifyError
from app.documents.assignment_selection import SelectionRuleError
from app.documents.assignment_service import AssignmentRuleError
from app.documents.models import ControlledDocument, DocumentReview, DocumentReviewAction
from app.documents.reference import (
    DUE_SOON_DAYS,
    EMPLOYEE_REVIEW_WINDOW_DAYS,
    MAX_DOCUMENT_REVISION,
    MAX_RESOLUTION_NOTES,
    MAX_REVIEW_ACTION_TEXT,
    MAX_REVIEW_NOTES,
    OPEN_REVIEW_STATUSES,
    REVIEW_ACTION_STATUSES,
    REVIEW_COMPLIANCE_LABELS,
    REVIEW_OUTCOMES,
    REVIEW_STATUSES,
    DepartmentScope,
    format_revision_display,
)
from app.documents.register_service import DocumentNotFoundError, review_compliance
from app.documents.review_schedule import calculate_next_review_schedule, format_frequency_label
from app.documents.review_workflow import (
    ReviewCommand,
    ReviewState,
    ReviewWorkflowError,
    apply_review_command,
    assert_single_open_review,
)
from app.documents.schemas import (
    DocumentReviewActionCreate,
    DocumentReviewActionOut,
    DocumentReviewActionResolve,
    DocumentReviewApprove,
    DocumentReviewCreate,
    DocumentReviewFeedbackUpdate,
    DocumentReviewListOut,
    DocumentReviewOut,
    DocumentReviewReassign,
    DocumentReviewSignOff,
    DocumentReviewVersioned,
    EligibleReviewerListOut,
    EligibleReviewerOut,
    NextStepOut,
    NextStepPrimaryActionOut,
    ReviewAssignmentSummaryOut,
    ReviewEmployeeAssignmentOut,
    ReviewGroupAssignmentOut,
    ReviewRoundOut,
    ReviewTrackerItemOut,
    ReviewTrackerOut,
)
from app.documents.service import Actor
from app.safety.site_calendar import site_today

REVIEWER_PERMISSION = Permission.DOCUMENT_CONTROL_REVIEW.value
MAX_REVIEWER_SEARCH_RESULTS = 50

ENTITY_TYPE = "documents.document_review"


class ReviewRuleError(ValueError):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


class ReviewNotFoundError(LookupError):
    pass


class ReviewConflictError(RuntimeError):
    def __init__(self, current: DocumentReviewOut) -> None:
        super().__init__("edit_conflict")
        self.current = current


def _collapse(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def _optional_notes(value: str | None, *, field: str) -> str | None:
    if value is None:
        return None
    text = _collapse(value)
    if not text:
        return None
    if len(text) > MAX_REVIEW_NOTES:
        raise ReviewRuleError(
            "notes_too_long",
            f"Keep notes under {MAX_REVIEW_NOTES} characters.",
            field=field,
        )
    return text


def _required_action_text(value: str, *, field: str) -> str:
    text = _collapse(value)
    if not text:
        raise ReviewRuleError("description_required", "Enter a description.", field=field)
    if len(text) > MAX_REVIEW_ACTION_TEXT:
        raise ReviewRuleError(
            "description_too_long",
            f"Keep the description under {MAX_REVIEW_ACTION_TEXT} characters.",
            field=field,
        )
    return text


def _optional_action_text(value: str | None, *, field: str) -> str | None:
    if value is None:
        return None
    text = _collapse(value)
    if not text:
        return None
    if len(text) > MAX_REVIEW_ACTION_TEXT:
        raise ReviewRuleError(
            "text_too_long",
            f"Keep the text under {MAX_REVIEW_ACTION_TEXT} characters.",
            field=field,
        )
    return text


def _normalize_revision(value: str) -> str:
    text = value.strip()
    if not text:
        raise ReviewRuleError("revision_required", "Enter a revision.", field="revision")
    if len(text) > MAX_DOCUMENT_REVISION:
        raise ReviewRuleError(
            "revision_too_long",
            f"Keep the revision under {MAX_DOCUMENT_REVISION} characters.",
            field="revision",
        )
    return text


def _normalize_resolution_notes(value: str) -> str:
    text = _collapse(value)
    if not text:
        raise ReviewRuleError(
            "resolution_notes_required",
            "Enter resolution notes.",
            field="resolutionNotes",
        )
    if len(text) > MAX_RESOLUTION_NOTES:
        raise ReviewRuleError(
            "resolution_notes_too_long",
            f"Keep resolution notes under {MAX_RESOLUTION_NOTES} characters.",
            field="resolutionNotes",
        )
    return text


def _entity_key(document_id: int, review_id: int) -> str:
    return f"controlled-documents/{document_id}/reviews/{review_id}"


def _workflow_rule(error: ReviewWorkflowError) -> ReviewRuleError:
    return ReviewRuleError(error.error, error.message)


def require_assigned(actor: Actor, review: DocumentReview) -> None:
    if actor.actor_id != review.assigned_reviewer_user_id:
        raise ReviewRuleError(
            "not_assigned_reviewer",
            "Only the assigned reviewer can perform this action.",
        )


def _eligible_reviewer_statement(*, q: str | None = None):
    filters = [
        User.status == "active",
        Role.active.is_(True),
        RolePermission.permission_code == REVIEWER_PERMISSION,
    ]
    text = q.strip() if q else ""
    if text:
        pattern = f"%{text}%"
        filters.append(or_(User.name.ilike(pattern), User.email.ilike(pattern)))
    return (
        select(User.id, User.name, User.email)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.code == UserRole.role_code)
        .join(RolePermission, RolePermission.role_code == Role.code)
        .where(*filters)
        .group_by(User.id, User.name, User.email)
        .order_by(func.lower(User.name), User.email)
        .limit(MAX_REVIEWER_SEARCH_RESULTS)
    )


def user_has_review_permission(db: Session, user_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.code == UserRole.role_code)
            .join(RolePermission, RolePermission.role_code == Role.code)
            .where(
                User.id == user_id,
                User.status == "active",
                Role.active.is_(True),
                RolePermission.permission_code == REVIEWER_PERMISSION,
            )
            .limit(1)
        )
        is not None
    )


def require_eligible_reviewer(db: Session, reviewer_id: str) -> uuid.UUID:
    """Active platform user who effectively holds ``documentControl.review``."""
    text = reviewer_id.strip()
    if not text:
        raise ReviewRuleError(
            "reviewer_required",
            "Select an assigned reviewer.",
            field="assignedReviewerUserId",
        )
    try:
        reviewer_uuid = uuid.UUID(text)
    except ValueError as error:
        raise ReviewRuleError(
            "reviewer_invalid",
            "Select a valid platform user as reviewer.",
            field="assignedReviewerUserId",
        ) from error
    user = db.get(User, reviewer_uuid)
    if user is None:
        raise ReviewRuleError(
            "reviewer_not_found",
            "Select a valid platform user as reviewer.",
            field="assignedReviewerUserId",
        )
    if user.status != "active":
        raise ReviewRuleError(
            "reviewer_inactive",
            "Assigned reviewer must be an active platform user.",
            field="assignedReviewerUserId",
        )
    if not user_has_review_permission(db, reviewer_uuid):
        raise ReviewRuleError(
            "reviewer_not_eligible",
            "Assigned reviewer must have Document Control review permission.",
            field="assignedReviewerUserId",
        )
    return reviewer_uuid


def list_eligible_reviewers(db: Session, *, q: str | None = None) -> EligibleReviewerListOut:
    rows = db.execute(_eligible_reviewer_statement(q=q)).all()
    return EligibleReviewerListOut(
        reviewers=[
            EligibleReviewerOut(id=str(user_id), name=name, email=email)
            for user_id, name, email in rows
        ]
    )


def _action_counts(review: DocumentReview) -> tuple[int, int]:
    actions = review.actions
    action_count = len(actions)
    open_action_count = sum(1 for row in actions if row.status == "open")
    return open_action_count, action_count


def _state(review: DocumentReview, *, pending_assignment_count: int = 0) -> ReviewState:
    open_action_count, action_count = _action_counts(review)
    return ReviewState(
        status=review.status,  # type: ignore[arg-type]
        assigned_reviewer_user_id=review.assigned_reviewer_user_id,
        signed_off_by=review.signed_off_by,
        requires_secondary_approval=review.requires_secondary_approval,
        revision_at_sign_off=review.revision_at_sign_off,
        revision_verified=review.revision_verified,
        open_action_count=open_action_count,
        action_count=action_count,
        pending_assignment_count=pending_assignment_count,
    )


def _state_for_signoff(db: Session, review: DocumentReview) -> ReviewState:
    return _state(
        review,
        pending_assignment_count=assignment_service.current_pending_count(db, review.id),
    )


def _snapshot(review: DocumentReview) -> dict[str, Any]:
    return {
        "id": review.id,
        "document_id": review.document_id,
        "status": review.status,
        "assigned_reviewer_user_id": review.assigned_reviewer_user_id,
        "due_date": review.due_date.isoformat(),
        "frequency_days_snapshot": review.frequency_days_snapshot,
        "frequency_unit_snapshot": getattr(review, "frequency_unit_snapshot", None) or "days",
        "started_at": review.started_at.isoformat() if review.started_at else None,
        "outcome": review.outcome,
        "general_findings": review.general_findings,
        "operator_feedback_summary": review.operator_feedback_summary,
        "additional_notes": review.additional_notes,
        "reviewer_notes": review.reviewer_notes,
        "revision_at_sign_off": review.revision_at_sign_off,
        "revision_verified": review.revision_verified,
        "signed_off_by": review.signed_off_by,
        "signed_off_at": review.signed_off_at.isoformat() if review.signed_off_at else None,
        "requires_secondary_approval": review.requires_secondary_approval,
        "secondary_approver": review.secondary_approver,
        "secondary_approved_at": (
            review.secondary_approved_at.isoformat() if review.secondary_approved_at else None
        ),
        "completed_at": review.completed_at.isoformat() if review.completed_at else None,
        "version": review.version,
    }


def _touch_review(review: DocumentReview, actor: Actor) -> None:
    review.version += 1
    review.updated_at = actor.now
    review.updated_by = actor.actor_id


def _audit_review(
    db: Session,
    *,
    actor: Actor,
    change_set_id: uuid.UUID,
    action: str,
    review: DocumentReview,
    old_value: dict[str, Any] | None,
    new_value: dict[str, Any] | None,
) -> None:
    record_changes(
        db,
        actor_id=actor.actor_id,
        change_set_id=change_set_id,
        occurred_at=actor.now,
        changes=[
            AuditChange(
                action=action,  # type: ignore[arg-type]
                entity_type=ENTITY_TYPE,
                entity_key=_entity_key(review.document_id, review.id),
                old_value=old_value,
                new_value=new_value,
            )
        ],
    )


def _audit_document(
    db: Session,
    *,
    actor: Actor,
    change_set_id: uuid.UUID,
    document: ControlledDocument,
    old_value: dict[str, Any],
    new_value: dict[str, Any],
) -> None:
    register_service._audit(  # noqa: SLF001
        db,
        actor=actor,
        change_set_id=change_set_id,
        action="update",
        row=document,
        old_value=old_value,
        new_value=new_value,
    )


def _days_until_due(due_next: dt.date | None, *, today: dt.date) -> tuple[int | None, int | None]:
    if due_next is None:
        return None, None
    delta = (due_next - today).days
    if delta < 0:
        return delta, abs(delta)
    return delta, 0


def _load_review(db: Session, review_id: int, *, for_update: bool = False) -> DocumentReview | None:
    options = (
        joinedload(DocumentReview.document).joinedload(ControlledDocument.department),
        joinedload(DocumentReview.actions),
    )
    if for_update:
        statement = select(DocumentReview).where(DocumentReview.id == review_id).with_for_update()
        review = db.scalars(statement).unique().one_or_none()
        if review is None:
            return None
        db.refresh(review, attribute_names=["document", "actions"])
        return review
    return db.get(DocumentReview, review_id, options=options)


def _out(
    review: DocumentReview,
    *,
    names: dict[str, str],
    today: dt.date,
    group_assignments: list[ReviewGroupAssignmentOut] | None = None,
    employee_assignments: list[ReviewEmployeeAssignmentOut] | None = None,
    assignment_summary: ReviewAssignmentSummaryOut | None = None,
    review_rounds: list[ReviewRoundOut] | None = None,
    current_round_id: int | None = None,
    pending_assignment_count: int = 0,
) -> DocumentReviewOut:
    open_action_count, action_count = _action_counts(review)
    document = review.document
    department = document.department
    assigned_name = people.actor_label(review.assigned_reviewer_user_id, names)
    signed_name = people.actor_label(review.signed_off_by, names) if review.signed_off_by else None
    secondary_name = (
        people.actor_label(review.secondary_approver, names) if review.secondary_approver else None
    )
    outcome_label = REVIEW_OUTCOMES[review.outcome] if review.outcome is not None else None
    actions = [
        DocumentReviewActionOut(
            id=action.id,
            description=action.description,
            existing_wording=action.existing_wording,
            proposed_change=action.proposed_change,
            reason_for_change=action.reason_for_change,
            status=action.status,
            status_label=REVIEW_ACTION_STATUSES[action.status],
            resolution_notes=action.resolution_notes,
            resolved_by=action.resolved_by,
            resolved_at=action.resolved_at,
            created_at=action.created_at,
            updated_at=action.updated_at,
        )
        for action in sorted(review.actions, key=lambda row: row.id)
    ]
    return DocumentReviewOut(
        id=review.id,
        document_id=review.document_id,
        document_number=document.document_number,
        document_title=document.title,
        document_type=document.document_type,
        department_code=department.code,
        department_name=department.name,
        document_revision=document.revision,
        document_revision_label=format_revision_display(document.revision),
        sharepoint_url=document.sharepoint_url,
        status=review.status,
        status_label=REVIEW_STATUSES[review.status],
        assigned_reviewer_user_id=review.assigned_reviewer_user_id,
        assigned_reviewer_name=assigned_name,
        due_date=review.due_date,
        started_at=review.started_at,
        frequency_days_snapshot=review.frequency_days_snapshot,
        frequency_unit_snapshot=getattr(review, "frequency_unit_snapshot", None) or "days",
        frequency_label=format_frequency_label(
            review.frequency_days_snapshot,
            getattr(review, "frequency_unit_snapshot", None) or "days",
        ),
        outcome=review.outcome,
        outcome_label=outcome_label,
        general_findings=review.general_findings,
        operator_feedback_summary=review.operator_feedback_summary,
        additional_notes=review.additional_notes,
        reviewer_notes=review.reviewer_notes,
        revision_at_sign_off=review.revision_at_sign_off,
        revision_verified=review.revision_verified,
        signed_off_by=review.signed_off_by,
        signed_off_by_name=signed_name,
        signed_off_at=review.signed_off_at,
        requires_secondary_approval=review.requires_secondary_approval,
        secondary_approver=review.secondary_approver,
        secondary_approver_name=secondary_name,
        secondary_approved_at=review.secondary_approved_at,
        completed_at=review.completed_at,
        open_action_count=open_action_count,
        action_count=action_count,
        actions=actions,
        group_assignments=group_assignments or [],
        employee_assignments=employee_assignments or [],
        assignment_summary=assignment_summary or ReviewAssignmentSummaryOut(),
        review_rounds=review_rounds or [],
        current_round_id=current_round_id,
        next_step=next_step(review, pending_assignment_count=pending_assignment_count),
        version=review.version,
        created_at=review.created_at,
        updated_at=review.updated_at,
    )


def _review_out_with_assignments(
    db: Session, review: DocumentReview, *, today: dt.date
) -> DocumentReviewOut:
    names = _names_for_reviews(db, [review])
    groups, employees, summary = assignment_service.load_assignments(db, review.id)
    rounds, current_round_id = assignment_service.load_rounds(db, review.id)
    return _out(
        review,
        names=names,
        today=today,
        group_assignments=groups,
        employee_assignments=employees,
        assignment_summary=summary,
        review_rounds=rounds,
        current_round_id=current_round_id,
        pending_assignment_count=assignment_service.current_pending_count(db, review.id),
    )


def _names_for_reviews(db: Session, reviews: list[DocumentReview]) -> dict[str, str]:
    actor_ids: list[str | None] = []
    for review in reviews:
        actor_ids.extend(
            [
                review.assigned_reviewer_user_id,
                review.signed_off_by,
                review.secondary_approver,
                review.created_by,
                review.updated_by,
            ]
        )
    return people.display_names(db, actor_ids)


def _locked_review(db: Session, review_id: int, version: int) -> DocumentReview:
    review = db.get(DocumentReview, review_id, with_for_update=True)
    if review is None:
        raise ReviewNotFoundError(review_id)
    if review.version != version:
        today = site_today(dt.datetime.now(dt.UTC))
        loaded = _load_review(db, review_id)
        if loaded is None:
            raise ReviewNotFoundError(review_id)
        names = _names_for_reviews(db, [loaded])
        raise ReviewConflictError(_out(loaded, names=names, today=today))
    review.actions = list(
        db.scalars(select(DocumentReviewAction).where(DocumentReviewAction.review_id == review.id))
    )
    return review


def _lock_document(db: Session, document_id: int) -> ControlledDocument:
    document = db.get(ControlledDocument, document_id, with_for_update=True)
    if document is None:
        raise DocumentNotFoundError(document_id)
    return document


def _complete_review(
    db: Session,
    *,
    review: DocumentReview,
    actor: Actor,
    change_set_id: uuid.UUID,
) -> None:
    document = _lock_document(db, review.document_id)
    old_document = register_service._snapshot(document)  # noqa: SLF001
    schedule = calculate_next_review_schedule(
        previous_due_next=document.due_next,
        review_frequency_days=review.frequency_days_snapshot,
        completed_at=actor.now,
        review_frequency_unit=getattr(review, "frequency_unit_snapshot", None) or "days",
    )
    document.last_completed_on = schedule.completed_date
    document.due_next = schedule.next_due_date
    register_service._touch(document, actor)  # noqa: SLF001
    new_document = register_service._snapshot(document)  # noqa: SLF001
    if old_document != new_document:
        _audit_document(
            db,
            actor=actor,
            change_set_id=change_set_id,
            document=document,
            old_value=old_document,
            new_value=new_document,
        )


def next_step(review: DocumentReview, *, pending_assignment_count: int = 0) -> NextStepOut:
    open_action_count, _action_count = _action_counts(review)
    status = review.status

    if status == "scheduled":
        return NextStepOut(
            code="start_review",
            title="Start the document review",
            description=(
                "This review is scheduled and ready to begin. Start the review to "
                "record findings, required changes, and sign-off."
            ),
            blocked_reason=None,
            primary_action=NextStepPrimaryActionOut(
                code="start_review",
                label="Start Review",
                disabled=False,
            ),
        )

    if status == "in_review":
        blocked = None
        disabled = False
        if pending_assignment_count > 0:
            plural = "employee" if pending_assignment_count == 1 else "employees"
            blocked = (
                f"{pending_assignment_count} {plural} on the current review round "
                "must be completed or excused before sign-off."
            )
            disabled = True
        return NextStepOut(
            code="prepare_signoff",
            title="Review document and prepare for sign-off",
            description=(
                "Record consolidated findings or operator feedback. If no document "
                "changes are needed, prepare the review for sign-off. Otherwise, "
                "record each required change first."
            ),
            blocked_reason=blocked,
            primary_action=NextStepPrimaryActionOut(
                code="prepare_signoff",
                label="Prepare for Sign-Off",
                disabled=disabled,
            ),
        )

    if status == "changes_required":
        plural = "change" if open_action_count == 1 else "changes"
        blocked = (
            f"{open_action_count} unresolved required {plural} must be resolved "
            "before this review can move to sign-off."
        )
        if pending_assignment_count > 0:
            pending_plural = "employee" if pending_assignment_count == 1 else "employees"
            blocked += (
                f" {pending_assignment_count} {pending_plural} on the current review "
                "round are also still pending."
            )
        return NextStepOut(
            code="resolve_changes",
            title="Resolve open required changes",
            description=(
                "Sign-off is paused until every recorded required change has been "
                "resolved with resolution notes."
            ),
            blocked_reason=blocked,
            primary_action=NextStepPrimaryActionOut(
                code="focus_changes",
                label="Review Open Changes",
                disabled=False,
            ),
        )

    if status == "ready_for_signoff":
        blocked = None
        if pending_assignment_count > 0:
            plural = "employee" if pending_assignment_count == 1 else "employees"
            blocked = (
                f"{pending_assignment_count} {plural} on the current review round "
                "must be completed or excused before sign-off."
            )
        return NextStepOut(
            code="complete_signoff",
            title="Complete reviewer sign-off",
            description=(
                "Verify the document revision and complete the required "
                "acknowledgments to "
                + (
                    "submit this review for secondary approval."
                    if review.requires_secondary_approval
                    else "formally complete this review and advance the document schedule."
                )
            ),
            blocked_reason=blocked,
            primary_action=NextStepPrimaryActionOut(
                code="focus_signoff",
                label="Go to Reviewer Sign-Off",
                disabled=blocked is not None,
            ),
        )

    if status == "pending_approval":
        return NextStepOut(
            code="secondary_approval",
            title="Secondary approval required",
            description=(
                "The assigned reviewer has signed off this review. A different "
                "authorized approver must record secondary approval to complete "
                "the cycle."
            ),
            blocked_reason=None,
            primary_action=NextStepPrimaryActionOut(
                code="focus_approval",
                label="Go to Secondary Approval",
                disabled=False,
            ),
        )

    return NextStepOut(
        code="completed",
        title="Review completed",
        description="This review cycle is complete and preserved as an immutable record.",
        blocked_reason=None,
        primary_action=None,
    )


def list_tracker(
    db: Session,
    *,
    today: dt.date | None = None,
    department_scope: DepartmentScope = "all",
) -> ReviewTrackerOut:
    from app.documents.department_scope import apply_department_scope
    from app.documents.models import Department

    as_of = today or site_today(dt.datetime.now(dt.UTC))
    soon = as_of + dt.timedelta(days=DUE_SOON_DAYS)
    open_review_id_sq = (
        select(DocumentReview.id)
        .where(
            DocumentReview.document_id == ControlledDocument.id,
            DocumentReview.status.in_(OPEN_REVIEW_STATUSES),
        )
        .order_by(DocumentReview.id.desc())
        .limit(1)
        .correlate(ControlledDocument)
        .scalar_subquery()
    )
    compliance_rank = case(
        (ControlledDocument.due_next.is_(None), 3),
        (ControlledDocument.due_next < as_of, 0),
        (ControlledDocument.due_next <= soon, 1),
        else_=2,
    )
    statement = (
        select(ControlledDocument, open_review_id_sq.label("open_review_id"))
        .options(joinedload(ControlledDocument.department))
        .join(ControlledDocument.department)
        .where(ControlledDocument.status == "active")
        .order_by(
            compliance_rank,
            ControlledDocument.due_next.asc().nulls_last(),
            ControlledDocument.document_number,
            ControlledDocument.id,
        )
    )
    statement = apply_department_scope(
        statement, department_scope=department_scope, department_code_column=Department.code
    )
    rows = list(db.execute(statement).unique())
    open_ids = [review_id for _doc, review_id in rows if review_id is not None]
    reviews_by_id: dict[int, DocumentReview] = {}
    if open_ids:
        loaded = list(
            db.scalars(
                select(DocumentReview)
                .where(DocumentReview.id.in_(open_ids))
                .options(joinedload(DocumentReview.actions))
            ).unique()
        )
        reviews_by_id = {row.id: row for row in loaded}
    names = _names_for_reviews(db, list(reviews_by_id.values()))

    items: list[ReviewTrackerItemOut] = []
    for document, open_review_id in rows:
        department = document.department
        compliance = review_compliance(document.due_next, today=as_of)
        days_until, days_overdue = _days_until_due(document.due_next, today=as_of)
        open_review_row = reviews_by_id.get(open_review_id) if open_review_id is not None else None
        items.append(
            ReviewTrackerItemOut(
                document_id=document.id,
                document_number=document.document_number,
                title=document.title,
                document_type=document.document_type,
                department_code=department.code,
                department_name=department.name,
                review_frequency_days=document.review_frequency_days,
                due_next=document.due_next,
                last_completed_on=document.last_completed_on,
                review_compliance=compliance,
                review_compliance_label=REVIEW_COMPLIANCE_LABELS[compliance],
                days_until_due=days_until,
                days_overdue=days_overdue,
                sharepoint_url=document.sharepoint_url,
                open_review_id=open_review_row.id if open_review_row else None,
                open_review_status=open_review_row.status if open_review_row else None,
                open_review_status_label=(
                    REVIEW_STATUSES[open_review_row.status] if open_review_row else None
                ),
                assigned_reviewer_user_id=(
                    open_review_row.assigned_reviewer_user_id if open_review_row else None
                ),
                assigned_reviewer_name=(
                    people.actor_label(open_review_row.assigned_reviewer_user_id, names)
                    if open_review_row
                    else None
                ),
                review_due_date=open_review_row.due_date if open_review_row else None,
            )
        )
    return ReviewTrackerOut(items=items)


def list_review_history(
    db: Session,
    *,
    department_scope: DepartmentScope = "all",
    limit: int = 100,
) -> DocumentReviewListOut:
    """Completed review cycles for a workspace (read-only history)."""
    from app.documents.department_scope import apply_department_scope
    from app.documents.models import Department

    capped = max(1, min(limit, 500))
    statement = (
        select(DocumentReview)
        .join(ControlledDocument, ControlledDocument.id == DocumentReview.document_id)
        .join(Department, Department.id == ControlledDocument.department_id)
        .options(
            joinedload(DocumentReview.document).joinedload(ControlledDocument.department),
            joinedload(DocumentReview.actions),
        )
        .where(DocumentReview.status == "completed")
        .order_by(
            DocumentReview.completed_at.desc().nulls_last(),
            DocumentReview.id.desc(),
        )
        .limit(capped)
    )
    statement = apply_department_scope(
        statement, department_scope=department_scope, department_code_column=Department.code
    )
    reviews = list(db.scalars(statement).unique())
    today = site_today(dt.datetime.now(dt.UTC))
    names = _names_for_reviews(db, reviews)
    return DocumentReviewListOut(reviews=[_out(row, names=names, today=today) for row in reviews])


def list_document_reviews(db: Session, document_id: int) -> DocumentReviewListOut:
    document = db.get(ControlledDocument, document_id)
    if document is None:
        raise DocumentNotFoundError(document_id)
    reviews = list(
        db.scalars(
            select(DocumentReview)
            .where(DocumentReview.document_id == document_id)
            .options(
                joinedload(DocumentReview.document).joinedload(ControlledDocument.department),
                joinedload(DocumentReview.actions),
            )
            .order_by(DocumentReview.created_at.desc(), DocumentReview.id.desc())
        ).unique()
    )
    today = site_today(dt.datetime.now(dt.UTC))
    names = _names_for_reviews(db, reviews)
    return DocumentReviewListOut(reviews=[_out(row, names=names, today=today) for row in reviews])


def get_review(db: Session, review_id: int) -> DocumentReviewOut:
    review = _load_review(db, review_id)
    if review is None:
        raise ReviewNotFoundError(review_id)
    today = site_today(dt.datetime.now(dt.UTC))
    return _review_out_with_assignments(db, review, today=today)


def lock_review_for_assignment(
    db: Session, review_id: int, version: int, actor: Actor
) -> DocumentReview:
    """Lock and touch a review for DOCCTRL-086 assignment mutations."""
    review = _locked_review(db, review_id, version)
    _touch_review(review, actor)
    return review


def create_review(
    db: Session, document_id: int, body: DocumentReviewCreate, actor: Actor
) -> DocumentReviewOut:
    document = _lock_document(db, document_id)
    if document.status == "archived":
        raise ReviewRuleError(
            "document_archived",
            "Restore the document before scheduling a review.",
            field="documentId",
        )
    reviewer_uuid = require_eligible_reviewer(db, body.assigned_reviewer_user_id)
    reviewer_id = str(reviewer_uuid)

    open_count = (
        db.scalar(
            select(func.count())
            .select_from(DocumentReview)
            .where(
                DocumentReview.document_id == document_id,
                DocumentReview.status.in_(OPEN_REVIEW_STATUSES),
            )
        )
        or 0
    )
    try:
        assert_single_open_review(open_count)
    except ReviewWorkflowError as error:
        raise _workflow_rule(error) from error

    today = site_today(actor.now)
    # Employee review window defaults to 14 days. Document anniversary (due_next)
    # is unchanged and remains the schedule-compliance signal on the register.
    due_date = body.due_date or (today + dt.timedelta(days=EMPLOYEE_REVIEW_WINDOW_DAYS))
    if due_date < today:
        raise ReviewRuleError(
            "due_date_in_past",
            "The review due date cannot be earlier than today.",
            field="dueDate",
        )

    assignment_notes = _optional_notes(body.additional_notes, field="additionalNotes")
    review = DocumentReview(
        document_id=document.id,
        status="scheduled",
        assigned_reviewer_user_id=reviewer_id,
        due_date=due_date,
        additional_notes=assignment_notes,
        frequency_days_snapshot=document.review_frequency_days,
        frequency_unit_snapshot=document.review_frequency_unit or "days",
        requires_secondary_approval=document.requires_secondary_approval,
        version=1,
        created_at=actor.now,
        created_by=actor.actor_id,
        updated_at=actor.now,
        updated_by=actor.actor_id,
    )
    db.add(review)
    change_set = uuid.uuid4()
    try:
        db.flush()
    except IntegrityError as error:
        raise ReviewRuleError(
            "open_review_exists",
            "This document already has an open review cycle.",
        ) from error
    document = db.get(
        ControlledDocument,
        document_id,
        options=(joinedload(ControlledDocument.department),),
    )
    if document is None:
        raise DocumentNotFoundError(document_id)
    review.document = document
    _audit_review(
        db,
        actor=actor,
        change_set_id=change_set,
        action="create",
        review=review,
        old_value=None,
        new_value=_snapshot(review),
    )
    document_notifications.notify_review_assigned(db, review=review, actor=actor)
    db.flush()

    if assignment_service.body_has_assignees(body):
        try:
            round_row = assignment_service.insert_round(
                db,
                review=review,
                actor=actor,
                kind="initial",
                assignment_date=today,
                due_date=due_date,
                reused_from_round_id=None,
            )
            assignment_service.apply_selection_to_round(
                db,
                review_id=review.id,
                round_row=round_row,
                selection=assignment_service.selection_from_body(body),
                actor=actor,
            )
            assignment_service.sync_open_round_feedback(db, review, actor)
            if assignment_service.round_employee_count(db, round_row.id) < 1:
                raise ReviewRuleError(
                    "assignees_required",
                    "Select at least one employee, or a group/filter with active members.",
                    field="groupIds",
                )
            db.flush()
            if getattr(body, "notify", True):
                assignment_notifications.confirm_assignments_and_notify(
                    db,
                    review_id=review.id,
                    round_id=round_row.id,
                    confirm=True,
                    actor=actor,
                )
        except (AssignmentRuleError, SelectionRuleError) as error:
            raise ReviewRuleError(
                error.error,
                error.message,
                field=error.field,
            ) from error
        except AssignmentNotifyError as error:
            raise ReviewRuleError(error.error, error.message) from error

    return _review_out_with_assignments(db, review, today=today)


def update_feedback(
    db: Session,
    review_id: int,
    body: DocumentReviewFeedbackUpdate,
    actor: Actor,
) -> DocumentReviewOut:
    review = _locked_review(db, review_id, body.version)
    require_assigned(actor, review)
    if review.status == "completed":
        raise ReviewRuleError(
            "review_completed",
            "Completed reviews cannot be modified.",
        )

    old = _snapshot(review)
    review.general_findings = _optional_notes(body.general_findings, field="generalFindings")
    review.operator_feedback_summary = _optional_notes(
        body.operator_feedback_summary, field="operatorFeedbackSummary"
    )
    review.additional_notes = _optional_notes(body.additional_notes, field="additionalNotes")
    review.reviewer_notes = _optional_notes(body.reviewer_notes, field="reviewerNotes")
    assignment_service.sync_open_round_feedback(db, review, actor)
    _touch_review(review, actor)
    new = _snapshot(review)
    if old != new:
        _audit_review(
            db,
            actor=actor,
            change_set_id=uuid.uuid4(),
            action="update",
            review=review,
            old_value=old,
            new_value=new,
        )
    db.flush()
    loaded = _load_review(db, review_id)
    if loaded is None:
        raise ReviewNotFoundError(review_id)
    names = _names_for_reviews(db, [loaded])
    return _out(loaded, names=names, today=site_today(actor.now))


def add_action(
    db: Session,
    review_id: int,
    body: DocumentReviewActionCreate,
    actor: Actor,
) -> DocumentReviewOut:
    review = _locked_review(db, review_id, body.version)
    require_assigned(actor, review)
    try:
        transition = apply_review_command(
            _state(review),
            ReviewCommand(type="identify_change"),
        )
    except ReviewWorkflowError as error:
        raise _workflow_rule(error) from error

    old = _snapshot(review)
    previous_status = review.status
    action = DocumentReviewAction(
        review_id=review.id,
        description=_required_action_text(body.description, field="description"),
        existing_wording=_optional_action_text(body.existing_wording, field="existingWording"),
        proposed_change=_optional_action_text(body.proposed_change, field="proposedChange"),
        reason_for_change=_optional_action_text(body.reason_for_change, field="reasonForChange"),
        status="open",
        created_at=actor.now,
        created_by=actor.actor_id,
        updated_at=actor.now,
        updated_by=actor.actor_id,
    )
    db.add(action)
    review.actions.append(action)
    review.status = transition.status
    _touch_review(review, actor)
    change_set = uuid.uuid4()
    _audit_review(
        db,
        actor=actor,
        change_set_id=change_set,
        action="update",
        review=review,
        old_value=old,
        new_value=_snapshot(review),
    )
    if previous_status != "changes_required" and review.status == "changes_required":
        document_notifications.notify_changes_required(db, review=review, actor=actor)
    db.flush()
    loaded = _load_review(db, review_id)
    if loaded is None:
        raise ReviewNotFoundError(review_id)
    names = _names_for_reviews(db, [loaded])
    return _out(loaded, names=names, today=site_today(actor.now))


def resolve_action(
    db: Session,
    review_id: int,
    action_id: int,
    body: DocumentReviewActionResolve,
    actor: Actor,
) -> DocumentReviewOut:
    review = _locked_review(db, review_id, body.version)
    require_assigned(actor, review)
    action = db.get(DocumentReviewAction, action_id)
    if action is None or action.review_id != review.id:
        raise ReviewRuleError(
            "action_not_found",
            "Required change was not found on this review.",
            field="actionId",
        )
    try:
        transition = apply_review_command(
            _state(review),
            ReviewCommand(type="resolve_change", action_status=action.status),  # type: ignore[arg-type]
        )
    except ReviewWorkflowError as error:
        raise _workflow_rule(error) from error

    old = _snapshot(review)
    action.status = "resolved"
    action.resolution_notes = _normalize_resolution_notes(body.resolution_notes)
    action.resolved_by = actor.actor_id
    action.resolved_at = actor.now
    action.updated_at = actor.now
    action.updated_by = actor.actor_id
    review.status = transition.status
    _touch_review(review, actor)
    _audit_review(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        review=review,
        old_value=old,
        new_value=_snapshot(review),
    )
    db.flush()
    loaded = _load_review(db, review_id)
    if loaded is None:
        raise ReviewNotFoundError(review_id)
    names = _names_for_reviews(db, [loaded])
    return _out(loaded, names=names, today=site_today(actor.now))


def start_review(
    db: Session, review_id: int, body: DocumentReviewVersioned, actor: Actor
) -> DocumentReviewOut:
    review = _locked_review(db, review_id, body.version)
    require_assigned(actor, review)
    try:
        transition = apply_review_command(_state(review), ReviewCommand(type="start"))
    except ReviewWorkflowError as error:
        raise _workflow_rule(error) from error

    old = _snapshot(review)
    review.status = transition.status
    review.started_at = review.started_at or actor.now
    _touch_review(review, actor)
    _audit_review(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        review=review,
        old_value=old,
        new_value=_snapshot(review),
    )
    db.flush()
    loaded = _load_review(db, review_id)
    if loaded is None:
        raise ReviewNotFoundError(review_id)
    names = _names_for_reviews(db, [loaded])
    return _out(loaded, names=names, today=site_today(actor.now))


def prepare_signoff(
    db: Session, review_id: int, body: DocumentReviewVersioned, actor: Actor
) -> DocumentReviewOut:
    review = _locked_review(db, review_id, body.version)
    require_assigned(actor, review)
    try:
        transition = apply_review_command(
            _state_for_signoff(db, review), ReviewCommand(type="prepare_signoff")
        )
    except ReviewWorkflowError as error:
        raise _workflow_rule(error) from error

    old = _snapshot(review)
    review.status = transition.status
    _touch_review(review, actor)
    _audit_review(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        review=review,
        old_value=old,
        new_value=_snapshot(review),
    )
    if review.status == "ready_for_signoff":
        document_notifications.notify_ready_for_signoff(db, review=review, actor=actor)
    db.flush()
    loaded = _load_review(db, review_id)
    if loaded is None:
        raise ReviewNotFoundError(review_id)
    names = _names_for_reviews(db, [loaded])
    return _out(loaded, names=names, today=site_today(actor.now))


def sign_off(
    db: Session, review_id: int, body: DocumentReviewSignOff, actor: Actor
) -> DocumentReviewOut:
    review = _locked_review(db, review_id, body.version)
    require_assigned(actor, review)
    revision = _normalize_revision(body.revision)
    if not body.revision_acknowledged:
        raise ReviewRuleError(
            "revision_ack_required",
            "Revision verification acknowledgment is required.",
            field="revisionAcknowledged",
        )
    try:
        transition = apply_review_command(
            _state_for_signoff(db, review),
            ReviewCommand(
                type="sign_off",
                actor_id=actor.actor_id,
                revision=revision,
                revision_acknowledged=body.revision_acknowledged,
            ),
        )
    except ReviewWorkflowError as error:
        raise _workflow_rule(error) from error

    old = _snapshot(review)
    change_set = uuid.uuid4()
    review.status = transition.status
    review.revision_verified = transition.revision_verified
    if not review.revision_at_sign_off:
        review.revision_at_sign_off = transition.revision_at_sign_off
    if not review.signed_off_at:
        review.signed_off_by = actor.actor_id
        review.signed_off_at = actor.now
    if transition.outcome is not None:
        review.outcome = transition.outcome
    assignment_service.close_open_round(db, review, actor)
    if transition.completed:
        review.completed_at = actor.now
    _touch_review(review, actor)
    _audit_review(
        db,
        actor=actor,
        change_set_id=change_set,
        action="update",
        review=review,
        old_value=old,
        new_value=_snapshot(review),
    )
    if transition.completed:
        _complete_review(db, review=review, actor=actor, change_set_id=change_set)
        document_notifications.notify_review_completed(db, review=review, actor=actor)
    elif review.status == "pending_approval":
        document_notifications.notify_approval_requested(db, review=review, actor=actor)
    db.flush()
    loaded = _load_review(db, review_id)
    if loaded is None:
        raise ReviewNotFoundError(review_id)
    names = _names_for_reviews(db, [loaded])
    return _out(loaded, names=names, today=site_today(actor.now))


def approve(
    db: Session, review_id: int, body: DocumentReviewApprove, actor: Actor
) -> DocumentReviewOut:
    review = _locked_review(db, review_id, body.version)
    try:
        transition = apply_review_command(
            _state_for_signoff(db, review),
            ReviewCommand(type="approve", actor_id=actor.actor_id),
        )
    except ReviewWorkflowError as error:
        raise _workflow_rule(error) from error

    old = _snapshot(review)
    change_set = uuid.uuid4()
    review.status = transition.status
    review.outcome = transition.outcome
    review.secondary_approver = actor.actor_id
    review.secondary_approved_at = actor.now
    review.completed_at = actor.now
    assignment_service.close_open_round(db, review, actor)
    _touch_review(review, actor)
    _audit_review(
        db,
        actor=actor,
        change_set_id=change_set,
        action="update",
        review=review,
        old_value=old,
        new_value=_snapshot(review),
    )
    _complete_review(db, review=review, actor=actor, change_set_id=change_set)
    document_notifications.notify_review_completed(db, review=review, actor=actor)
    db.flush()
    loaded = _load_review(db, review_id)
    if loaded is None:
        raise ReviewNotFoundError(review_id)
    names = _names_for_reviews(db, [loaded])
    return _out(loaded, names=names, today=site_today(actor.now))


def reassign(
    db: Session, review_id: int, body: DocumentReviewReassign, actor: Actor
) -> DocumentReviewOut:
    review = _locked_review(db, review_id, body.version)
    reviewer_uuid = require_eligible_reviewer(db, body.assigned_reviewer_user_id)
    reviewer_id = str(reviewer_uuid)
    try:
        apply_review_command(
            _state(review),
            ReviewCommand(type="reassign", next_reviewer_user_id=reviewer_id),
        )
    except ReviewWorkflowError as error:
        raise _workflow_rule(error) from error

    old = _snapshot(review)
    previous = review.assigned_reviewer_user_id
    review.assigned_reviewer_user_id = reviewer_id
    _touch_review(review, actor)
    new = _snapshot(review)
    audit_new = dict(new)
    audit_new["previous_assigned_reviewer_user_id"] = previous
    _audit_review(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        review=review,
        old_value=old,
        new_value=audit_new,
    )
    if previous != reviewer_id:
        document_notifications.notify_review_reassigned(db, review=review, actor=actor)
    db.flush()
    loaded = _load_review(db, review_id)
    if loaded is None:
        raise ReviewNotFoundError(review_id)
    names = _names_for_reviews(db, [loaded])
    return _out(loaded, names=names, today=site_today(actor.now))
