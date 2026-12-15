"""DOCCTRL-086: assign review groups and expand frozen employee assignments.

The platform-user reviewer (``assigned_reviewer_user_id``) remains the workflow
owner. Group expansion creates historical employee rows that survive later
membership changes on live groups.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.recorder import AuditChange, record_changes
from app.documents.models import (
    DocumentReview,
    DocumentReviewRound,
    ReviewEmployee,
    ReviewEmployeeAssignment,
    ReviewGroup,
    ReviewGroupAssignment,
    ReviewGroupMember,
    ReviewRoundSopCopy,
)
from app.documents.reference import (
    MAX_EXCUSED_REASON,
    REVIEW_ASSIGNMENT_STATUSES,
    REVIEW_GROUP_FUNCTIONS,
    REVIEW_ROUND_KINDS,
    REVIEW_ROUND_STATUSES,
    REVIEW_SHIFTS,
)
from app.documents.assignment_selection import ResolvedSelection, resolve_selection
from app.documents.email_generation import notification_email_eligible
from app.documents.schemas import (
    AssignmentSelectionIn,
    ReviewAssignmentSummaryOut,
    ReviewEmployeeAssignmentOut,
    ReviewEmployeeAssignmentUpdate,
    ReviewGroupAssignIn,
    ReviewGroupAssignmentOut,
    ReviewRoundOut,
    ReviewRoundSopCopyOut,
)
from app.documents.service import Actor
from app.safety.site_calendar import site_today

GROUP_ENTITY = "documents.review_group_assignment"
EMPLOYEE_ENTITY = "documents.review_employee_assignment"


class AssignmentRuleError(ValueError):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


class AssignmentNotFoundError(LookupError):
    pass


class RoundNotFoundError(LookupError):
    pass


def _group_key(assignment_id: int) -> str:
    return f"review-group-assignments/{assignment_id}"


def _employee_key(assignment_id: int) -> str:
    return f"review-employee-assignments/{assignment_id}"


def _audit(
    db: Session,
    *,
    actor: Actor,
    change_set_id: uuid.UUID,
    action: str,
    entity_type: str,
    entity_key: str,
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
                entity_type=entity_type,
                entity_key=entity_key,
                old_value=old_value,
                new_value=new_value,
            )
        ],
    )


def _group_assignment_out(
    row: ReviewGroupAssignment, *, expanded_member_count: int = 0
) -> ReviewGroupAssignmentOut:
    return ReviewGroupAssignmentOut(
        id=row.id,
        review_id=row.review_id,
        round_id=row.round_id,
        group_id=row.group_id,
        group_code=row.group_code,
        group_name=row.group_name,
        shift=row.shift,
        shift_label=REVIEW_SHIFTS.get(row.shift, row.shift),
        function=row.function,
        function_label=REVIEW_GROUP_FUNCTIONS.get(row.function, row.function),
        active=row.active,
        assigned_at=row.assigned_at,
        removed_at=row.removed_at,
        expanded_member_count=expanded_member_count,
    )


@dataclass(frozen=True, slots=True)
class _LiveEmailMeta:
    email: str | None
    origin: str | None
    verified: bool


def _live_emails_for_assignments(
    db: Session, rows: list[ReviewEmployeeAssignment]
) -> dict[int, _LiveEmailMeta]:
    ids = [row.employee_id for row in rows]
    if not ids:
        return {}
    return {
        employee_id: _LiveEmailMeta(
            email=email,
            origin=origin,
            verified=bool(verified) if email else False,
        )
        for employee_id, email, origin, verified in db.execute(
            select(
                ReviewEmployee.id,
                ReviewEmployee.email,
                ReviewEmployee.email_origin,
                ReviewEmployee.email_verified,
            ).where(ReviewEmployee.id.in_(ids))
        ).all()
    }


def _employee_assignment_out(
    row: ReviewEmployeeAssignment,
    *,
    live_email: _LiveEmailMeta | None = None,
) -> ReviewEmployeeAssignmentOut:
    from app.documents.reference import ASSIGNMENT_NOTIFICATION_STATUSES

    email = live_email.email if live_email else None
    origin = live_email.origin if live_email else None
    verified = live_email.verified if live_email else False
    eligible = notification_email_eligible(
        email=email,
        email_origin=origin,
        email_verified=verified,
    )
    return ReviewEmployeeAssignmentOut(
        id=row.id,
        review_id=row.review_id,
        round_id=row.round_id,
        group_assignment_id=row.group_assignment_id,
        source_group_id=row.source_group_id,
        employee_id=row.employee_id,
        employee_public_id=row.employee_public_id,
        employee_number=row.employee_number,
        full_name=row.full_name,
        employment_organization=row.employment_organization,
        source_system=row.source_system,
        shift=row.shift,
        functional_area=row.functional_area,
        group_code=row.group_code,
        group_name=row.group_name,
        status=row.status,  # type: ignore[arg-type]
        status_label=REVIEW_ASSIGNMENT_STATUSES.get(row.status, row.status),
        excused_reason=row.excused_reason,
        completed_at=row.completed_at,
        status_changed_at=row.status_changed_at,
        email=email,
        email_available=bool(email),
        email_origin=origin,
        email_verified=verified,
        notification_eligible=eligible,
        notification_status=row.notification_status,
        notification_status_label=ASSIGNMENT_NOTIFICATION_STATUSES.get(
            row.notification_status, row.notification_status
        ),
        notified_email=row.notified_email,
        notified_at=row.notified_at,
        notification_error=row.notification_error,
    )


def _group_snapshot(row: ReviewGroupAssignment) -> dict[str, Any]:
    return {
        "id": row.id,
        "review_id": row.review_id,
        "round_id": row.round_id,
        "group_id": row.group_id,
        "group_code": row.group_code,
        "group_name": row.group_name,
        "shift": row.shift,
        "function": row.function,
        "active": row.active,
        "removed_at": row.removed_at.isoformat() if row.removed_at else None,
    }


def _employee_snapshot(row: ReviewEmployeeAssignment) -> dict[str, Any]:
    return {
        "id": row.id,
        "review_id": row.review_id,
        "round_id": row.round_id,
        "employee_id": row.employee_id,
        "full_name": row.full_name,
        "status": row.status,
        "excused_reason": row.excused_reason,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "group_code": row.group_code,
    }


def _current_round_id(db: Session, review_id: int) -> int | None:
    open_id = db.scalar(
        select(DocumentReviewRound.id).where(
            DocumentReviewRound.review_id == review_id,
            DocumentReviewRound.status == "open",
        )
    )
    if open_id is not None:
        return int(open_id)
    latest = db.scalar(
        select(DocumentReviewRound.id)
        .where(DocumentReviewRound.review_id == review_id)
        .order_by(DocumentReviewRound.round_number.desc(), DocumentReviewRound.id.desc())
        .limit(1)
    )
    return int(latest) if latest is not None else None


def load_assignments(
    db: Session, review_id: int
) -> tuple[
    list[ReviewGroupAssignmentOut],
    list[ReviewEmployeeAssignmentOut],
    ReviewAssignmentSummaryOut,
]:
    round_id = _current_round_id(db, review_id)
    if round_id is None:
        return [], [], ReviewAssignmentSummaryOut()
    groups = list(
        db.scalars(
            select(ReviewGroupAssignment)
            .where(ReviewGroupAssignment.round_id == round_id)
            .order_by(ReviewGroupAssignment.id)
        )
    )
    employees = list(
        db.scalars(
            select(ReviewEmployeeAssignment)
            .where(ReviewEmployeeAssignment.round_id == round_id)
            .order_by(ReviewEmployeeAssignment.full_name, ReviewEmployeeAssignment.id)
        )
    )
    email_by_id = _live_emails_for_assignments(db, employees)
    expanded_counts: dict[int, int] = {}
    for employee in employees:
        if employee.group_assignment_id is not None:
            expanded_counts[employee.group_assignment_id] = (
                expanded_counts.get(employee.group_assignment_id, 0) + 1
            )
    pending = sum(1 for row in employees if row.status == "pending")
    completed = sum(1 for row in employees if row.status == "completed")
    excused = sum(1 for row in employees if row.status == "excused")
    return (
        [
            _group_assignment_out(row, expanded_member_count=expanded_counts.get(row.id, 0))
            for row in groups
        ],
        [
            _employee_assignment_out(row, live_email=email_by_id.get(row.employee_id))
            for row in employees
        ],
        ReviewAssignmentSummaryOut(
            pending=pending,
            completed=completed,
            excused=excused,
            total=len(employees),
        ),
    )


def _expand_group_members(
    db: Session,
    *,
    review_id: int,
    round_id: int,
    group_assignment: ReviewGroupAssignment,
    actor: Actor,
    change_set_id: uuid.UUID,
) -> int:
    members = list(
        db.scalars(
            select(ReviewGroupMember)
            .where(
                ReviewGroupMember.group_id == group_assignment.group_id,
                ReviewGroupMember.active.is_(True),
            )
            .order_by(ReviewGroupMember.id)
        )
    )
    if not members:
        return 0

    employee_ids = [member.employee_id for member in members]
    employees = {
        row.id: row
        for row in db.scalars(
            select(ReviewEmployee).where(
                ReviewEmployee.id.in_(employee_ids),
                ReviewEmployee.active.is_(True),
            )
        )
    }
    existing_ids = set(
        db.scalars(
            select(ReviewEmployeeAssignment.employee_id).where(
                ReviewEmployeeAssignment.round_id == round_id,
                ReviewEmployeeAssignment.employee_id.in_(employee_ids),
            )
        )
    )

    created = 0
    for member in members:
        employee = employees.get(member.employee_id)
        if employee is None or employee.id in existing_ids:
            continue
        row = ReviewEmployeeAssignment(
            review_id=review_id,
            round_id=round_id,
            group_assignment_id=group_assignment.id,
            source_group_id=group_assignment.group_id,
            employee_id=employee.id,
            employee_public_id=employee.employee_id,
            employee_number=employee.employee_number,
            full_name=employee.full_name,
            employment_organization=employee.employment_organization,
            source_system=employee.source_system,
            shift=employee.shift,
            functional_area=employee.functional_area,
            group_code=group_assignment.group_code,
            group_name=group_assignment.group_name,
            status="pending",
            excused_reason=None,
            completed_at=None,
            status_changed_at=actor.now,
            status_changed_by=actor.actor_id,
            created_at=actor.now,
            created_by=actor.actor_id,
            updated_at=actor.now,
            updated_by=actor.actor_id,
        )
        db.add(row)
        db.flush()
        _audit(
            db,
            actor=actor,
            change_set_id=change_set_id,
            action="create",
            entity_type=EMPLOYEE_ENTITY,
            entity_key=_employee_key(row.id),
            old_value=None,
            new_value=_employee_snapshot(row),
        )
        existing_ids.add(employee.id)
        created += 1
    return created


def assign_groups(
    db: Session,
    review_id: int,
    body: ReviewGroupAssignIn,
    actor: Actor,
    *,
    lock_review,
) -> None:
    """Assign groups and expand membership. ``lock_review`` bumps review version."""
    review = lock_review(db, review_id, body.version, actor)
    if review.status == "completed":
        raise AssignmentRuleError(
            "review_completed",
            "Completed reviews cannot receive new assignment groups.",
        )
    unique_ids = _unique_ids(body.group_ids)
    if not unique_ids:
        raise AssignmentRuleError(
            "group_ids_required",
            "Select at least one review group.",
            field="groupIds",
        )
    round_row = ensure_initial_round(db, review, actor)
    assign_groups_to_round(
        db,
        review_id=review_id,
        round_row=round_row,
        group_ids=unique_ids,
        actor=actor,
    )


def _unique_ids(values: list[int]) -> list[int]:
    unique: list[int] = []
    seen: set[int] = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        unique.append(value)
    return unique


def assign_groups_to_round(
    db: Session,
    *,
    review_id: int,
    round_row: DocumentReviewRound,
    group_ids: list[int],
    actor: Actor,
) -> int:
    """Assign groups on one round and expand active members. Returns new employees."""
    unique_ids = _unique_ids(group_ids)
    if not unique_ids:
        return 0
    _require_writable_round(round_row)

    groups = {
        row.id: row
        for row in db.scalars(
            select(ReviewGroup).where(ReviewGroup.id.in_(unique_ids)).with_for_update()
        )
    }
    missing = [group_id for group_id in unique_ids if group_id not in groups]
    if missing:
        raise AssignmentRuleError(
            "group_not_found",
            "One or more selected groups were not found.",
            field="groupIds",
        )
    inactive = [row.code for row in groups.values() if not row.active]
    if inactive:
        raise AssignmentRuleError(
            "group_inactive",
            f"Reactivate inactive groups before assigning: {', '.join(inactive)}.",
            field="groupIds",
        )

    existing = {
        row.group_id: row
        for row in db.scalars(
            select(ReviewGroupAssignment)
            .where(
                ReviewGroupAssignment.round_id == round_row.id,
                ReviewGroupAssignment.group_id.in_(unique_ids),
            )
            .with_for_update()
        )
    }

    change_set = uuid.uuid4()
    created = 0
    for group_id in unique_ids:
        group = groups[group_id]
        current = existing.get(group_id)
        if current is not None and current.active:
            created += _expand_group_members(
                db,
                review_id=review_id,
                round_id=round_row.id,
                group_assignment=current,
                actor=actor,
                change_set_id=change_set,
            )
            continue

        if current is not None:
            old = _group_snapshot(current)
            current.active = True
            current.group_code = group.code
            current.group_name = group.name
            current.shift = group.shift
            current.function = group.function
            current.assigned_at = actor.now
            current.assigned_by = actor.actor_id
            current.removed_at = None
            current.removed_by = None
            current.updated_at = actor.now
            current.updated_by = actor.actor_id
            _audit(
                db,
                actor=actor,
                change_set_id=change_set,
                action="update",
                entity_type=GROUP_ENTITY,
                entity_key=_group_key(current.id),
                old_value=old,
                new_value=_group_snapshot(current),
            )
            group_assignment = current
        else:
            group_assignment = ReviewGroupAssignment(
                review_id=review_id,
                round_id=round_row.id,
                group_id=group.id,
                group_code=group.code,
                group_name=group.name,
                shift=group.shift,
                function=group.function,
                active=True,
                assigned_at=actor.now,
                assigned_by=actor.actor_id,
                removed_at=None,
                removed_by=None,
                created_at=actor.now,
                created_by=actor.actor_id,
                updated_at=actor.now,
                updated_by=actor.actor_id,
            )
            db.add(group_assignment)
            db.flush()
            _audit(
                db,
                actor=actor,
                change_set_id=change_set,
                action="create",
                entity_type=GROUP_ENTITY,
                entity_key=_group_key(group_assignment.id),
                old_value=None,
                new_value=_group_snapshot(group_assignment),
            )

        created += _expand_group_members(
            db,
            review_id=review_id,
            round_id=round_row.id,
            group_assignment=group_assignment,
            actor=actor,
            change_set_id=change_set,
        )
    db.flush()
    return created


def remove_group_assignment(
    db: Session,
    review_id: int,
    group_assignment_id: int,
    version: int,
    actor: Actor,
    *,
    lock_review,
) -> None:
    review = lock_review(db, review_id, version, actor)
    if review.status == "completed":
        raise AssignmentRuleError(
            "review_completed",
            "Completed reviews cannot change assignment groups.",
        )
    row = db.scalar(
        select(ReviewGroupAssignment)
        .where(
            ReviewGroupAssignment.id == group_assignment_id,
            ReviewGroupAssignment.review_id == review_id,
        )
        .with_for_update()
    )
    if row is None:
        raise AssignmentNotFoundError(group_assignment_id)
    _require_writable_round(_round_for_assignment(db, row.round_id))
    if not row.active:
        return

    old = _group_snapshot(row)
    row.active = False
    row.removed_at = actor.now
    row.removed_by = actor.actor_id
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        entity_type=GROUP_ENTITY,
        entity_key=_group_key(row.id),
        old_value=old,
        new_value=_group_snapshot(row),
    )
    db.flush()


def update_employee_assignment(
    db: Session,
    review_id: int,
    assignment_id: int,
    body: ReviewEmployeeAssignmentUpdate,
    actor: Actor,
    *,
    lock_review,
    require_assigned_reviewer: bool = False,
) -> None:
    review = lock_review(db, review_id, body.version, actor)
    if require_assigned_reviewer and review.assigned_reviewer_user_id != actor.actor_id:
        raise AssignmentRuleError(
            "not_assigned_reviewer",
            "Only the assigned reviewer or a review manager can update assignment status.",
        )
    if review.status == "completed":
        raise AssignmentRuleError(
            "review_completed",
            "Completed reviews cannot change assignment statuses.",
        )
    row = db.scalar(
        select(ReviewEmployeeAssignment)
        .where(
            ReviewEmployeeAssignment.id == assignment_id,
            ReviewEmployeeAssignment.review_id == review_id,
        )
        .with_for_update()
    )
    if row is None:
        raise AssignmentNotFoundError(assignment_id)
    _require_writable_round(_round_for_assignment(db, row.round_id))

    status = body.status
    if status not in REVIEW_ASSIGNMENT_STATUSES:
        raise AssignmentRuleError(
            "status_invalid",
            "Status must be Pending, Completed, or Excused.",
            field="status",
        )

    excused_reason: str | None = None
    completed_at = None
    if status == "excused":
        text = (body.excused_reason or "").strip()
        if not text:
            raise AssignmentRuleError(
                "excused_reason_required",
                "Enter a reason when marking an assignment Excused.",
                field="excusedReason",
            )
        if len(text) > MAX_EXCUSED_REASON:
            raise AssignmentRuleError(
                "excused_reason_too_long",
                f"Keep the reason under {MAX_EXCUSED_REASON} characters.",
                field="excusedReason",
            )
        excused_reason = text
    elif status == "completed":
        completed_at = actor.now
        if body.excused_reason is not None and body.excused_reason.strip():
            raise AssignmentRuleError(
                "excused_reason_not_allowed",
                "Excused reason applies only when status is Excused.",
                field="excusedReason",
            )
    elif body.excused_reason is not None and body.excused_reason.strip():
        raise AssignmentRuleError(
            "excused_reason_not_allowed",
            "Excused reason applies only when status is Excused.",
            field="excusedReason",
        )

    if (
        row.status == status
        and row.excused_reason == excused_reason
        and (row.completed_at is not None) == (completed_at is not None)
    ):
        return

    old = _employee_snapshot(row)
    row.status = status
    row.excused_reason = excused_reason
    row.completed_at = completed_at
    row.status_changed_at = actor.now
    row.status_changed_by = actor.actor_id
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        entity_type=EMPLOYEE_ENTITY,
        entity_key=_employee_key(row.id),
        old_value=old,
        new_value=_employee_snapshot(row),
    )
    db.flush()


def assignment_counts(db: Session, review_id: int) -> dict[str, int]:
    rows = db.execute(
        select(ReviewEmployeeAssignment.status, func.count())
        .where(ReviewEmployeeAssignment.review_id == review_id)
        .group_by(ReviewEmployeeAssignment.status)
    ).all()
    counts = {status: 0 for status in REVIEW_ASSIGNMENT_STATUSES}
    for status, count in rows:
        counts[status] = int(count)
    counts["total"] = sum(counts[status] for status in REVIEW_ASSIGNMENT_STATUSES)
    return counts


ROUND_ENTITY = "documents.review_round"


def _round_key(round_id: int) -> str:
    return f"document-review-rounds/{round_id}"


def _require_writable_round(round_row: DocumentReviewRound) -> None:
    if round_row.status != "open":
        raise AssignmentRuleError(
            "round_closed",
            "Closed review rounds keep their assignment history and cannot be changed.",
        )


def _round_for_assignment(db: Session, round_id: int) -> DocumentReviewRound:
    row = db.get(DocumentReviewRound, round_id)
    if row is None:
        raise AssignmentRuleError(
            "round_closed",
            "Closed review rounds keep their assignment history and cannot be changed.",
        )
    return row


def open_round(db: Session, review_id: int, *, lock: bool = False) -> DocumentReviewRound | None:
    statement = select(DocumentReviewRound).where(
        DocumentReviewRound.review_id == review_id,
        DocumentReviewRound.status == "open",
    )
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def _round_snapshot(row: DocumentReviewRound) -> dict[str, Any]:
    return {
        "id": row.id,
        "review_id": row.review_id,
        "round_number": row.round_number,
        "kind": row.kind,
        "status": row.status,
        "assignment_date": row.assignment_date.isoformat(),
        "due_date": row.due_date.isoformat(),
        "reused_from_round_id": row.reused_from_round_id,
        "general_findings": row.general_findings,
        "operator_feedback_summary": row.operator_feedback_summary,
        "additional_notes": row.additional_notes,
        "reviewer_notes": row.reviewer_notes,
        "closed_at": row.closed_at.isoformat() if row.closed_at else None,
    }


def insert_round(
    db: Session,
    *,
    review: DocumentReview,
    actor: Actor,
    kind: str,
    assignment_date: dt.date,
    due_date: dt.date,
    reused_from_round_id: int | None,
) -> DocumentReviewRound:
    number = int(
        db.scalar(
            select(func.coalesce(func.max(DocumentReviewRound.round_number), 0)).where(
                DocumentReviewRound.review_id == review.id
            )
        )
        or 0
    )
    row = DocumentReviewRound(
        review_id=review.id,
        round_number=number + 1,
        kind=kind,
        status="open",
        required=True,
        assignment_date=assignment_date,
        due_date=due_date,
        reused_from_round_id=reused_from_round_id,
        general_findings=None,
        operator_feedback_summary=None,
        additional_notes=None,
        reviewer_notes=None,
        closed_at=None,
        created_at=actor.now,
        created_by=actor.actor_id,
        updated_at=actor.now,
        updated_by=actor.actor_id,
    )
    db.add(row)
    db.flush()
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="create",
        entity_type=ROUND_ENTITY,
        entity_key=_round_key(row.id),
        old_value=None,
        new_value=_round_snapshot(row),
    )
    return row


def ensure_initial_round(
    db: Session, review: DocumentReview, actor: Actor
) -> DocumentReviewRound:
    """Open the first round for the legacy group-assign path, or return the open one."""
    current = open_round(db, review.id, lock=True)
    if current is not None:
        sync_open_round_feedback(db, review, actor)
        return current
    existing = db.scalar(
        select(func.count())
        .select_from(DocumentReviewRound)
        .where(DocumentReviewRound.review_id == review.id)
    )
    if existing:
        raise AssignmentRuleError(
            "round_closed",
            "Start a follow-up review round to assign reviewers again.",
        )
    created = insert_round(
        db,
        review=review,
        actor=actor,
        kind="initial",
        assignment_date=site_today(actor.now),
        due_date=review.due_date,
        reused_from_round_id=None,
    )
    sync_open_round_feedback(db, review, actor)
    return created


def selection_from_body(body: Any) -> AssignmentSelectionIn:
    """Build a selection payload from create/round bodies (extra fields ignored)."""
    pairs = getattr(body, "shift_function_pairs", None) or []
    return AssignmentSelectionIn(
        group_ids=list(getattr(body, "group_ids", None) or []),
        shifts=list(getattr(body, "shifts", None) or []),
        functions=list(getattr(body, "functions", None) or []),
        shift_function_pairs=list(pairs),
        employee_ids=list(getattr(body, "employee_ids", None) or []),
    )


def body_has_assignees(body: Any) -> bool:
    selection = selection_from_body(body)
    return bool(
        selection.group_ids
        or selection.shifts
        or selection.functions
        or selection.shift_function_pairs
        or selection.employee_ids
    )


def apply_selection_to_round(
    db: Session,
    *,
    review_id: int,
    round_row: DocumentReviewRound,
    selection: AssignmentSelectionIn | ResolvedSelection,
    actor: Actor,
) -> ResolvedSelection:
    """Expand selection onto a round: groups snapshotted, employees frozen uniquely."""
    resolved = (
        selection
        if isinstance(selection, ResolvedSelection)
        else resolve_selection(db, selection)
    )
    if resolved.group_ids:
        assign_groups_to_round(
            db,
            review_id=review_id,
            round_row=round_row,
            group_ids=resolved.group_ids,
            actor=actor,
        )
    # Assign every resolved employee (group members + filters + individuals).
    # Existing round rows are skipped inside assign_employees_to_round.
    assign_employees_to_round(
        db,
        review_id=review_id,
        round_row=round_row,
        employee_ids=resolved.employee_id_list,
        actor=actor,
    )
    return resolved


def assign_employees_to_round(
    db: Session,
    *,
    review_id: int,
    round_row: DocumentReviewRound,
    employee_ids: list[int],
    actor: Actor,
) -> int:
    unique_ids = _unique_ids(employee_ids)
    if not unique_ids:
        return 0
    _require_writable_round(round_row)
    employees = {
        row.id: row
        for row in db.scalars(
            select(ReviewEmployee).where(ReviewEmployee.id.in_(unique_ids)).with_for_update()
        )
    }
    missing = [employee_id for employee_id in unique_ids if employee_id not in employees]
    if missing:
        raise AssignmentRuleError(
            "employee_not_found",
            "One or more selected employees were not found.",
            field="employeeIds",
        )
    inactive = [row.full_name for row in employees.values() if not row.active]
    if inactive:
        raise AssignmentRuleError(
            "employee_inactive",
            f"Reactivate inactive employees before assigning: {', '.join(inactive)}.",
            field="employeeIds",
        )
    existing_ids = set(
        db.scalars(
            select(ReviewEmployeeAssignment.employee_id).where(
                ReviewEmployeeAssignment.round_id == round_row.id,
                ReviewEmployeeAssignment.employee_id.in_(unique_ids),
            )
        )
    )
    change_set = uuid.uuid4()
    created = 0
    for employee_id in unique_ids:
        employee = employees[employee_id]
        if employee.id in existing_ids:
            continue
        row = ReviewEmployeeAssignment(
            review_id=review_id,
            round_id=round_row.id,
            group_assignment_id=None,
            source_group_id=None,
            employee_id=employee.id,
            employee_public_id=employee.employee_id,
            employee_number=employee.employee_number,
            full_name=employee.full_name,
            employment_organization=employee.employment_organization,
            source_system=employee.source_system,
            shift=employee.shift,
            functional_area=employee.functional_area,
            group_code=None,
            group_name=None,
            status="pending",
            excused_reason=None,
            completed_at=None,
            status_changed_at=actor.now,
            status_changed_by=actor.actor_id,
            created_at=actor.now,
            created_by=actor.actor_id,
            updated_at=actor.now,
            updated_by=actor.actor_id,
        )
        db.add(row)
        db.flush()
        _audit(
            db,
            actor=actor,
            change_set_id=change_set,
            action="create",
            entity_type=EMPLOYEE_ENTITY,
            entity_key=_employee_key(row.id),
            old_value=None,
            new_value=_employee_snapshot(row),
        )
        existing_ids.add(employee.id)
        created += 1
    return created


def round_employee_count(db: Session, round_id: int) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(ReviewEmployeeAssignment)
            .where(ReviewEmployeeAssignment.round_id == round_id)
        )
        or 0
    )


def copy_round_assignments(
    db: Session,
    *,
    source: DocumentReviewRound,
    target: DocumentReviewRound,
    actor: Actor,
) -> int:
    """Copy frozen group and employee snapshots onto a new round as Pending."""
    _require_writable_round(target)
    groups = list(
        db.scalars(
            select(ReviewGroupAssignment)
            .where(
                ReviewGroupAssignment.round_id == source.id,
                ReviewGroupAssignment.active.is_(True),
            )
            .order_by(ReviewGroupAssignment.id)
        )
    )
    employees = list(
        db.scalars(
            select(ReviewEmployeeAssignment)
            .where(ReviewEmployeeAssignment.round_id == source.id)
            .order_by(ReviewEmployeeAssignment.id)
        )
    )
    change_set = uuid.uuid4()
    group_map: dict[int, int] = {}
    for group in groups:
        row = ReviewGroupAssignment(
            review_id=target.review_id,
            round_id=target.id,
            group_id=group.group_id,
            group_code=group.group_code,
            group_name=group.group_name,
            shift=group.shift,
            function=group.function,
            active=True,
            assigned_at=actor.now,
            assigned_by=actor.actor_id,
            removed_at=None,
            removed_by=None,
            created_at=actor.now,
            created_by=actor.actor_id,
            updated_at=actor.now,
            updated_by=actor.actor_id,
        )
        db.add(row)
        db.flush()
        group_map[group.id] = row.id
        _audit(
            db,
            actor=actor,
            change_set_id=change_set,
            action="create",
            entity_type=GROUP_ENTITY,
            entity_key=_group_key(row.id),
            old_value=None,
            new_value=_group_snapshot(row),
        )
    created = 0
    for employee in employees:
        mapped_group = (
            group_map.get(employee.group_assignment_id)
            if employee.group_assignment_id is not None
            else None
        )
        row = ReviewEmployeeAssignment(
            review_id=target.review_id,
            round_id=target.id,
            group_assignment_id=mapped_group,
            source_group_id=employee.source_group_id,
            employee_id=employee.employee_id,
            employee_public_id=employee.employee_public_id,
            employee_number=employee.employee_number,
            full_name=employee.full_name,
            employment_organization=employee.employment_organization,
            source_system=employee.source_system,
            shift=employee.shift,
            functional_area=employee.functional_area,
            group_code=employee.group_code,
            group_name=employee.group_name,
            status="pending",
            excused_reason=None,
            completed_at=None,
            status_changed_at=actor.now,
            status_changed_by=actor.actor_id,
            created_at=actor.now,
            created_by=actor.actor_id,
            updated_at=actor.now,
            updated_by=actor.actor_id,
        )
        db.add(row)
        db.flush()
        _audit(
            db,
            actor=actor,
            change_set_id=change_set,
            action="create",
            entity_type=EMPLOYEE_ENTITY,
            entity_key=_employee_key(row.id),
            old_value=None,
            new_value=_employee_snapshot(row),
        )
        created += 1
    return created


def _apply_feedback(round_row: DocumentReviewRound, review: DocumentReview, actor: Actor) -> None:
    round_row.general_findings = review.general_findings
    round_row.operator_feedback_summary = review.operator_feedback_summary
    round_row.additional_notes = review.additional_notes
    round_row.reviewer_notes = review.reviewer_notes
    round_row.updated_at = actor.now
    round_row.updated_by = actor.actor_id


def sync_open_round_feedback(db: Session, review: DocumentReview, actor: Actor) -> None:
    row = open_round(db, review.id, lock=True)
    if row is None:
        return
    _apply_feedback(row, review, actor)
    db.flush()


def close_open_round(
    db: Session, review: DocumentReview, actor: Actor
) -> DocumentReviewRound | None:
    """Freeze the open round's feedback and assignment history."""
    row = open_round(db, review.id, lock=True)
    if row is None:
        return None
    old = _round_snapshot(row)
    _apply_feedback(row, review, actor)
    row.status = "closed"
    row.closed_at = actor.now
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        entity_type=ROUND_ENTITY,
        entity_key=_round_key(row.id),
        old_value=old,
        new_value=_round_snapshot(row),
    )
    db.flush()
    return row


def current_pending_count(db: Session, review_id: int) -> int:
    round_id = db.scalar(
        select(DocumentReviewRound.id).where(
            DocumentReviewRound.review_id == review_id,
            DocumentReviewRound.status == "open",
            DocumentReviewRound.required.is_(True),
        )
    )
    if round_id is None:
        return 0
    return int(
        db.scalar(
            select(func.count())
            .select_from(ReviewEmployeeAssignment)
            .where(
                ReviewEmployeeAssignment.round_id == round_id,
                ReviewEmployeeAssignment.status == "pending",
            )
        )
        or 0
    )


def _summary(employees: list[ReviewEmployeeAssignment]) -> ReviewAssignmentSummaryOut:
    pending = sum(1 for row in employees if row.status == "pending")
    completed = sum(1 for row in employees if row.status == "completed")
    excused = sum(1 for row in employees if row.status == "excused")
    return ReviewAssignmentSummaryOut(
        pending=pending,
        completed=completed,
        excused=excused,
        total=len(employees),
    )


def load_rounds(db: Session, review_id: int) -> tuple[list[ReviewRoundOut], int | None]:
    rounds = list(
        db.scalars(
            select(DocumentReviewRound)
            .where(DocumentReviewRound.review_id == review_id)
            .order_by(DocumentReviewRound.round_number, DocumentReviewRound.id)
        )
    )
    if not rounds:
        return [], None
    round_ids = [row.id for row in rounds]
    groups = list(
        db.scalars(
            select(ReviewGroupAssignment)
            .where(ReviewGroupAssignment.round_id.in_(round_ids))
            .order_by(ReviewGroupAssignment.id)
        )
    )
    employees = list(
        db.scalars(
            select(ReviewEmployeeAssignment)
            .where(ReviewEmployeeAssignment.round_id.in_(round_ids))
            .order_by(ReviewEmployeeAssignment.full_name, ReviewEmployeeAssignment.id)
        )
    )
    sop_rows = list(
        db.scalars(select(ReviewRoundSopCopy).where(ReviewRoundSopCopy.round_id.in_(round_ids)))
    )
    groups_by_round: dict[int, list[ReviewGroupAssignment]] = {row.id: [] for row in rounds}
    employees_by_round: dict[int, list[ReviewEmployeeAssignment]] = {row.id: [] for row in rounds}
    sop_by_round: dict[int, ReviewRoundSopCopyOut] = {
        row.round_id: ReviewRoundSopCopyOut(
            id=row.id,
            review_id=row.review_id,
            round_id=row.round_id,
            original_filename=row.original_filename,
            content_type=row.content_type,
            file_extension=row.file_extension,
            byte_size=row.byte_size,
            user_confirmed_revision=row.user_confirmed_revision,
            status=row.status,
            error_message=row.error_message,
            uploaded_at=row.uploaded_at,
            uploaded_by=row.uploaded_by,
            complete_packet_ready=row.status == "ready"
            and (row.file_extension == "pdf" or bool(row.converted_pdf_relpath)),
        )
        for row in sop_rows
    }
    for group in groups:
        groups_by_round.setdefault(group.round_id, []).append(group)
    for employee in employees:
        employees_by_round.setdefault(employee.round_id, []).append(employee)
    email_by_id = _live_emails_for_assignments(db, employees)
    current_id = next((row.id for row in rounds if row.status == "open"), None)
    outputs: list[ReviewRoundOut] = []
    for row in rounds:
        round_employees = employees_by_round.get(row.id, [])
        expanded: dict[int, int] = {}
        for employee in round_employees:
            if employee.group_assignment_id is not None:
                expanded[employee.group_assignment_id] = (
                    expanded.get(employee.group_assignment_id, 0) + 1
                )
        outputs.append(
            ReviewRoundOut(
                id=row.id,
                review_id=row.review_id,
                round_number=row.round_number,
                kind=row.kind,
                kind_label=REVIEW_ROUND_KINDS.get(row.kind, row.kind),
                status=row.status,
                status_label=REVIEW_ROUND_STATUSES.get(row.status, row.status),
                required=row.required,
                assignment_date=row.assignment_date,
                due_date=row.due_date,
                reused_from_round_id=row.reused_from_round_id,
                general_findings=row.general_findings,
                operator_feedback_summary=row.operator_feedback_summary,
                additional_notes=row.additional_notes,
                reviewer_notes=row.reviewer_notes,
                closed_at=row.closed_at,
                group_assignments=[
                    _group_assignment_out(
                        group, expanded_member_count=expanded.get(group.id, 0)
                    )
                    for group in groups_by_round.get(row.id, [])
                ],
                employee_assignments=[
                    _employee_assignment_out(
                        employee, live_email=email_by_id.get(employee.employee_id)
                    )
                    for employee in round_employees
                ],
                assignment_summary=_summary(round_employees),
                sop_copy=sop_by_round.get(row.id),
            )
        )
    return outputs, current_id
