"""DOCCTRL-086: assign review groups and expand frozen employee assignments.

The platform-user reviewer (``assigned_reviewer_user_id``) remains the workflow
owner. Group expansion creates historical employee rows that survive later
membership changes on live groups.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.recorder import AuditChange, record_changes
from app.documents.models import (
    ReviewEmployee,
    ReviewEmployeeAssignment,
    ReviewGroup,
    ReviewGroupAssignment,
    ReviewGroupMember,
)
from app.documents.reference import (
    MAX_EXCUSED_REASON,
    REVIEW_ASSIGNMENT_STATUSES,
    REVIEW_GROUP_FUNCTIONS,
    REVIEW_SHIFTS,
)
from app.documents.schemas import (
    ReviewAssignmentSummaryOut,
    ReviewEmployeeAssignmentOut,
    ReviewEmployeeAssignmentUpdate,
    ReviewGroupAssignIn,
    ReviewGroupAssignmentOut,
)
from app.documents.service import Actor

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


def _employee_assignment_out(row: ReviewEmployeeAssignment) -> ReviewEmployeeAssignmentOut:
    return ReviewEmployeeAssignmentOut(
        id=row.id,
        review_id=row.review_id,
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
    )


def _group_snapshot(row: ReviewGroupAssignment) -> dict[str, Any]:
    return {
        "id": row.id,
        "review_id": row.review_id,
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
        "employee_id": row.employee_id,
        "full_name": row.full_name,
        "status": row.status,
        "excused_reason": row.excused_reason,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "group_code": row.group_code,
    }


def load_assignments(
    db: Session, review_id: int
) -> tuple[
    list[ReviewGroupAssignmentOut],
    list[ReviewEmployeeAssignmentOut],
    ReviewAssignmentSummaryOut,
]:
    groups = list(
        db.scalars(
            select(ReviewGroupAssignment)
            .where(ReviewGroupAssignment.review_id == review_id)
            .order_by(ReviewGroupAssignment.id)
        )
    )
    employees = list(
        db.scalars(
            select(ReviewEmployeeAssignment)
            .where(ReviewEmployeeAssignment.review_id == review_id)
            .order_by(ReviewEmployeeAssignment.full_name, ReviewEmployeeAssignment.id)
        )
    )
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
        [_employee_assignment_out(row) for row in employees],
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
                ReviewEmployeeAssignment.review_id == review_id,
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

    unique_ids: list[int] = []
    seen: set[int] = set()
    for group_id in body.group_ids:
        if group_id in seen:
            continue
        seen.add(group_id)
        unique_ids.append(group_id)
    if not unique_ids:
        raise AssignmentRuleError(
            "group_ids_required",
            "Select at least one review group.",
            field="groupIds",
        )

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
                ReviewGroupAssignment.review_id == review_id,
                ReviewGroupAssignment.group_id.in_(unique_ids),
            )
            .with_for_update()
        )
    }

    change_set = uuid.uuid4()
    for group_id in unique_ids:
        group = groups[group_id]
        current = existing.get(group_id)
        if current is not None and current.active:
            # Still expand any new active members not yet assigned.
            _expand_group_members(
                db,
                review_id=review_id,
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

        _expand_group_members(
            db,
            review_id=review_id,
            group_assignment=group_assignment,
            actor=actor,
            change_set_id=change_set,
        )
    db.flush()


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
