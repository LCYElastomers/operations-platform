"""Production SOP review plans — planning without formal review records."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.audit.recorder import AuditChange, record_changes
from app.auth import people
from app.documents import assignment_selection, review_service
from app.documents.models import (
    ControlledDocument,
    Department,
    DocumentReview,
    DocumentReviewPlan,
)
from app.documents.reference import (
    EMPLOYEE_REVIEW_WINDOW_DAYS,
    OPEN_REVIEW_STATUSES,
    REVIEW_COMPLIANCE_LABELS,
)
from app.documents.register_service import review_compliance
from app.documents.schemas import (
    AssignmentPreviewOut,
    AssignmentSelectionIn,
    DocumentReviewCreate,
    DocumentReviewOut,
    ReviewPlanActivateIn,
    ReviewPlanBoardOut,
    ReviewPlanBoardRowOut,
    ReviewPlanCreate,
    ReviewPlanListOut,
    ReviewPlanOut,
    ReviewPlanUpdate,
    ShiftFunctionPairIn,
)
from app.documents.service import Actor
from app.safety.site_calendar import site_today

ENTITY_TYPE = "documents.review_plan"
PLAN_STATUS_LABELS = {
    "draft": "Draft",
    "ready": "Ready to Start",
    "active": "Active",
    "canceled": "Canceled",
}
PRODUCTION_CODE = "PROD"


class ReviewPlanError(Exception):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


class ReviewPlanNotFoundError(LookupError):
    def __init__(self, plan_id: int) -> None:
        super().__init__(plan_id)
        self.plan_id = plan_id


def _optional_remarks(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _selection_dict(body: ReviewPlanCreate | ReviewPlanUpdate | AssignmentSelectionIn) -> dict[str, Any]:
    if isinstance(body, AssignmentSelectionIn):
        pairs = body.shift_function_pairs
        return {
            "groupIds": list(body.group_ids),
            "shifts": list(body.shifts),
            "functions": list(body.functions),
            "shiftFunctionPairs": [
                {"shift": pair.shift, "function": pair.function} for pair in pairs
            ],
            "employeeIds": list(body.employee_ids),
        }
    pairs = getattr(body, "shift_function_pairs", None) or []
    return {
        "groupIds": list(getattr(body, "group_ids", None) or []),
        "shifts": list(getattr(body, "shifts", None) or []),
        "functions": list(getattr(body, "functions", None) or []),
        "shiftFunctionPairs": [
            {"shift": pair.shift, "function": pair.function} for pair in pairs
        ],
        "employeeIds": list(getattr(body, "employee_ids", None) or []),
    }


def selection_from_plan(plan: DocumentReviewPlan) -> AssignmentSelectionIn:
    raw = plan.selection or {}
    pairs_raw = raw.get("shiftFunctionPairs") or raw.get("shift_function_pairs") or []
    pairs: list[ShiftFunctionPairIn] = []
    for item in pairs_raw:
        if isinstance(item, dict):
            pairs.append(
                ShiftFunctionPairIn(
                    shift=str(item.get("shift") or ""),
                    function=str(item.get("function") or ""),
                )
            )
    return AssignmentSelectionIn(
        group_ids=[int(x) for x in (raw.get("groupIds") or raw.get("group_ids") or [])],
        shifts=[str(x) for x in (raw.get("shifts") or [])],
        functions=[str(x) for x in (raw.get("functions") or [])],
        shift_function_pairs=pairs,
        employee_ids=[int(x) for x in (raw.get("employeeIds") or raw.get("employee_ids") or [])],
    )


def _has_selection(selection: AssignmentSelectionIn) -> bool:
    return bool(
        selection.group_ids
        or selection.shifts
        or selection.functions
        or selection.shift_function_pairs
        or selection.employee_ids
    )


def _preview_or_empty(db: Session, selection: AssignmentSelectionIn) -> AssignmentPreviewOut:
    if not _has_selection(selection):
        return AssignmentPreviewOut()
    try:
        return assignment_selection.preview_selection(db, selection)
    except assignment_selection.SelectionRuleError:
        return AssignmentPreviewOut(
            selection_labels=[],
            unique_employee_count=0,
            with_email_count=0,
            without_email_count=0,
            group_ids=list(selection.group_ids),
            shifts=list(selection.shifts),
            functions=list(selection.functions),
            employee_ids=list(selection.employee_ids),
        )


def _production_document(db: Session, document_id: int) -> ControlledDocument:
    # Lock the document row only — joinedload + FOR UPDATE is invalid on Postgres
    # (nullable outer-join side cannot be locked).
    document = db.get(ControlledDocument, document_id, with_for_update=True)
    if document is None:
        raise ReviewPlanError("document_not_found", "No such controlled document.")
    department = document.department
    if department is None:
        department = db.get(Department, document.department_id)
    if department is None or department.code != PRODUCTION_CODE:
        raise ReviewPlanError(
            "production_only",
            "Review plans are only available for Production SOPs.",
            field="documentId",
        )
    document.department = department
    if document.status != "active":
        raise ReviewPlanError(
            "document_inactive",
            "Only active Production SOPs can be planned for review.",
            field="documentId",
        )
    return document


def _open_review_id(db: Session, document_id: int) -> int | None:
    return db.scalar(
        select(DocumentReview.id)
        .where(
            DocumentReview.document_id == document_id,
            DocumentReview.status.in_(OPEN_REVIEW_STATUSES),
        )
        .order_by(DocumentReview.id.desc())
        .limit(1)
    )


def _days(due_next: dt.date | None, today: dt.date) -> tuple[int | None, int | None]:
    if due_next is None:
        return None, None
    delta = (due_next - today).days
    if delta >= 0:
        return delta, None
    return None, abs(delta)


def _audit(
    db: Session,
    *,
    actor: Actor,
    action: str,
    plan: DocumentReviewPlan,
    old_value: dict[str, Any] | None,
    new_value: dict[str, Any] | None,
) -> None:
    record_changes(
        db,
        actor_id=actor.actor_id,
        change_set_id=uuid.uuid4(),
        occurred_at=actor.now,
        changes=[
            AuditChange(
                action=action,  # type: ignore[arg-type]
                entity_type=ENTITY_TYPE,
                entity_key=f"plans/{plan.id}",
                old_value=old_value,
                new_value=new_value,
            )
        ],
    )


def _snapshot(plan: DocumentReviewPlan) -> dict[str, Any]:
    return {
        "id": plan.id,
        "documentId": plan.document_id,
        "coordinatorUserId": plan.coordinator_user_id,
        "tentativeAssignmentDate": plan.tentative_assignment_date.isoformat(),
        "tentativeDueDate": plan.tentative_due_date.isoformat(),
        "status": plan.status,
        "selection": plan.selection,
        "planningRemarks": plan.planning_remarks,
        "activatedReviewId": plan.activated_review_id,
    }


def _plan_out(db: Session, plan: DocumentReviewPlan, *, today: dt.date) -> ReviewPlanOut:
    document = plan.document
    if document is None:
        document = db.get(
            ControlledDocument,
            plan.document_id,
            options=(joinedload(ControlledDocument.department),),
        )
    assert document is not None
    department = document.department
    if department is None:
        department = db.get(Department, document.department_id)
    assert department is not None
    selection = selection_from_plan(plan)
    preview = _preview_or_empty(db, selection)
    names = people.display_names(db, [plan.coordinator_user_id])
    compliance = review_compliance(document.due_next, today=today)
    days_until, days_overdue = _days(document.due_next, today)
    open_id = _open_review_id(db, document.id)
    revision = document.revision
    return ReviewPlanOut(
        id=plan.id,
        document_id=document.id,
        document_number=document.document_number,
        document_title=document.title,
        document_revision=revision,
        document_revision_label=revision if revision else "Not Verified",
        department_code=department.code,
        sharepoint_url=document.sharepoint_url,
        due_next=document.due_next,
        review_compliance=compliance,
        review_compliance_label=REVIEW_COMPLIANCE_LABELS.get(compliance, compliance),
        days_until_due=days_until,
        days_overdue=days_overdue,
        coordinator_user_id=plan.coordinator_user_id,
        coordinator_name=names.get(plan.coordinator_user_id) or plan.coordinator_user_id,
        tentative_assignment_date=plan.tentative_assignment_date,
        tentative_due_date=plan.tentative_due_date,
        planning_remarks=plan.planning_remarks,
        status=plan.status,
        status_label=PLAN_STATUS_LABELS.get(plan.status, plan.status),
        selection=selection,
        selection_labels=preview.selection_labels,
        proposed_reviewer_count=preview.unique_employee_count,
        email_ready_count=preview.with_email_count,
        missing_email_count=preview.without_email_count,
        open_review_id=open_id,
        open_review_warning=open_id is not None and plan.status in {"draft", "ready"},
        packet_status="planning_preview" if plan.status in {"draft", "ready"} else "official",
        packet_status_label=(
            "Planning preview available"
            if plan.status in {"draft", "ready"}
            else "Official forms after activation"
        ),
        activated_at=plan.activated_at,
        activated_review_id=plan.activated_review_id,
        created_at=plan.created_at,
        updated_at=plan.updated_at,
    )


def create_plan(db: Session, body: ReviewPlanCreate, actor: Actor) -> ReviewPlanOut:
    document = _production_document(db, body.document_id)
    reviewer = review_service.require_eligible_reviewer(db, body.coordinator_user_id)
    today = site_today(actor.now)
    assignment_date = body.tentative_assignment_date or today
    due_date = body.tentative_due_date or (
        assignment_date + dt.timedelta(days=EMPLOYEE_REVIEW_WINDOW_DAYS)
    )
    if due_date < assignment_date:
        raise ReviewPlanError(
            "due_before_assignment",
            "Employee due date cannot be earlier than the assignment date.",
            field="tentativeDueDate",
        )
    status = body.status if body.status in {"draft", "ready"} else "draft"
    selection = AssignmentSelectionIn(
        group_ids=body.group_ids,
        shifts=body.shifts,
        functions=body.functions,
        shift_function_pairs=body.shift_function_pairs,
        employee_ids=body.employee_ids,
    )
    if status == "ready" and not _has_selection(selection):
        raise ReviewPlanError(
            "assignees_required",
            "Select reviewers before marking the plan ready to start.",
            field="employeeIds",
        )
    plan = DocumentReviewPlan(
        document_id=document.id,
        coordinator_user_id=str(reviewer),
        tentative_assignment_date=assignment_date,
        tentative_due_date=due_date,
        selection=_selection_dict(selection),
        planning_remarks=_optional_remarks(body.planning_remarks),
        status=status,
        created_at=actor.now,
        created_by=actor.actor_id,
        updated_at=actor.now,
        updated_by=actor.actor_id,
    )
    db.add(plan)
    try:
        db.flush()
    except IntegrityError as error:
        raise ReviewPlanError(
            "open_plan_exists",
            "This document already has a draft or ready review plan.",
            field="documentId",
        ) from error
    plan.document = document
    _audit(db, actor=actor, action="create", plan=plan, old_value=None, new_value=_snapshot(plan))
    return _plan_out(db, plan, today=today)


def get_plan(db: Session, plan_id: int) -> ReviewPlanOut:
    plan = db.get(
        DocumentReviewPlan,
        plan_id,
        options=(joinedload(DocumentReviewPlan.document).joinedload(ControlledDocument.department),),
    )
    if plan is None:
        raise ReviewPlanNotFoundError(plan_id)
    return _plan_out(db, plan, today=site_today(dt.datetime.now(dt.UTC)))


def update_plan(db: Session, plan_id: int, body: ReviewPlanUpdate, actor: Actor) -> ReviewPlanOut:
    plan = db.get(DocumentReviewPlan, plan_id, with_for_update=True)
    if plan is None:
        raise ReviewPlanNotFoundError(plan_id)
    if plan.status not in {"draft", "ready"}:
        raise ReviewPlanError(
            "plan_not_editable",
            "Only draft or ready plans can be edited.",
        )
    old = _snapshot(plan)
    _production_document(db, plan.document_id)
    if body.coordinator_user_id is not None:
        reviewer = review_service.require_eligible_reviewer(db, body.coordinator_user_id)
        plan.coordinator_user_id = str(reviewer)
    if body.tentative_assignment_date is not None:
        plan.tentative_assignment_date = body.tentative_assignment_date
    if body.tentative_due_date is not None:
        plan.tentative_due_date = body.tentative_due_date
    if plan.tentative_due_date < plan.tentative_assignment_date:
        raise ReviewPlanError(
            "due_before_assignment",
            "Employee due date cannot be earlier than the assignment date.",
            field="tentativeDueDate",
        )
    if body.planning_remarks is not None:
        plan.planning_remarks = _optional_remarks(body.planning_remarks)
    current = selection_from_plan(plan)
    selection = AssignmentSelectionIn(
        group_ids=body.group_ids if body.group_ids is not None else list(current.group_ids),
        shifts=body.shifts if body.shifts is not None else list(current.shifts),
        functions=body.functions if body.functions is not None else list(current.functions),
        shift_function_pairs=(
            body.shift_function_pairs
            if body.shift_function_pairs is not None
            else list(current.shift_function_pairs)
        ),
        employee_ids=(
            body.employee_ids if body.employee_ids is not None else list(current.employee_ids)
        ),
    )
    plan.selection = _selection_dict(selection)
    if body.status is not None:
        if body.status not in {"draft", "ready"}:
            raise ReviewPlanError(
                "invalid_status",
                "Plans can only be set to draft or ready while editing.",
                field="status",
            )
        if body.status == "ready" and not _has_selection(selection):
            raise ReviewPlanError(
                "assignees_required",
                "Select reviewers before marking the plan ready to start.",
                field="employeeIds",
            )
        plan.status = body.status
    plan.updated_at = actor.now
    plan.updated_by = actor.actor_id
    db.flush()
    _audit(db, actor=actor, action="update", plan=plan, old_value=old, new_value=_snapshot(plan))
    return _plan_out(db, plan, today=site_today(actor.now))


def cancel_plan(db: Session, plan_id: int, actor: Actor) -> ReviewPlanOut:
    plan = db.get(DocumentReviewPlan, plan_id, with_for_update=True)
    if plan is None:
        raise ReviewPlanNotFoundError(plan_id)
    if plan.status not in {"draft", "ready"}:
        raise ReviewPlanError("plan_not_cancelable", "Only draft or ready plans can be canceled.")
    old = _snapshot(plan)
    plan.status = "canceled"
    plan.updated_at = actor.now
    plan.updated_by = actor.actor_id
    db.flush()
    _audit(db, actor=actor, action="update", plan=plan, old_value=old, new_value=_snapshot(plan))
    return _plan_out(db, plan, today=site_today(actor.now))


def activate_plan(
    db: Session, plan_id: int, body: ReviewPlanActivateIn, actor: Actor
) -> DocumentReviewOut:
    if not body.confirmed:
        raise ReviewPlanError(
            "confirmation_required",
            "Confirm Start Review before activating this plan.",
            field="confirmed",
        )
    plan = db.get(DocumentReviewPlan, plan_id, with_for_update=True)
    if plan is None:
        raise ReviewPlanNotFoundError(plan_id)
    if plan.status == "active" and plan.activated_review_id is not None:
        # Idempotent: return the already-created review.
        return review_service.get_review(db, plan.activated_review_id)
    if plan.status not in {"draft", "ready"}:
        raise ReviewPlanError(
            "plan_not_activatable",
            "Only draft or ready plans can be started.",
        )
    document = _production_document(db, plan.document_id)
    selection = selection_from_plan(plan)
    if not _has_selection(selection):
        raise ReviewPlanError(
            "assignees_required",
            "Select reviewers before starting the review.",
            field="employeeIds",
        )
    # Strict re-resolve validates active employees / groups at activation time.
    assignment_selection.resolve_selection(db, selection)
    old = _snapshot(plan)
    create_body = DocumentReviewCreate(
        assigned_reviewer_user_id=plan.coordinator_user_id,
        due_date=plan.tentative_due_date,
        additional_notes=plan.planning_remarks,
        group_ids=selection.group_ids,
        shifts=selection.shifts,
        functions=selection.functions,
        shift_function_pairs=selection.shift_function_pairs,
        employee_ids=selection.employee_ids,
        notify=body.notify,
    )
    review_out = review_service.create_review(db, document.id, create_body, actor)
    plan.status = "active"
    plan.activated_at = actor.now
    plan.activated_review_id = review_out.id
    plan.updated_at = actor.now
    plan.updated_by = actor.actor_id
    try:
        db.flush()
    except IntegrityError as error:
        raise ReviewPlanError(
            "activation_failed",
            "The plan could not be linked to the new review.",
        ) from error
    _audit(db, actor=actor, action="update", plan=plan, old_value=old, new_value=_snapshot(plan))
    return review_out


def render_planning_packet(
    db: Session,
    plan_id: int,
    *,
    extra_feedback_pages: int = 0,
) -> tuple[bytes, str]:
    """On-demand planning preview PDF. No review/snapshot/notification side effects."""
    from app.documents import packet_template_service
    from app.documents.production_review_pdf import (
        MAX_EXTRA_FEEDBACK_PAGES,
        ProductionFormContext,
        make_assignee_row,
        render_production_review_forms,
    )

    plan = db.get(
        DocumentReviewPlan,
        plan_id,
        options=(joinedload(DocumentReviewPlan.document),),
    )
    if plan is None:
        raise ReviewPlanNotFoundError(plan_id)
    if plan.status not in {"draft", "ready"}:
        raise ReviewPlanError(
            "plan_preview_unavailable",
            "Planning preview is only available for draft or ready plans.",
        )
    document = plan.document or db.get(ControlledDocument, plan.document_id)
    if document is None:
        raise ReviewPlanError("document_not_found", "No such controlled document.")
    selection = selection_from_plan(plan)
    preview = _preview_or_empty(db, selection)
    assignees = tuple(
        make_assignee_row(
            shift=row.shift,
            full_name=row.full_name,
            employee_number=row.employee_number,
            employee_id=row.id,
            first_name=getattr(row, "first_name", None),
            last_name=getattr(row, "last_name", None),
        )
        for row in preview.employees
        if row.active
    )
    extra = max(0, min(int(extra_feedback_pages), MAX_EXTRA_FEEDBACK_PAGES))
    template = packet_template_service.load_production_settings(db)
    if extra_feedback_pages <= 0:
        extra = max(0, min(int(template.default_extra_feedback_pages), MAX_EXTRA_FEEDBACK_PAGES))
    names = people.display_names(db, [plan.coordinator_user_id])
    ctx = ProductionFormContext(
        document_number=document.document_number,
        document_title=document.title,
        revision=document.revision,
        date_issued=plan.tentative_assignment_date,
        date_due=plan.tentative_due_date,
        round_number=1,
        assignees=assignees,
        extra_feedback_pages=extra,
        template=template,
        is_sample=False,
        planning_preview=True,
        coordinator_name=names.get(plan.coordinator_user_id) or plan.coordinator_user_id,
        assigned_groups=tuple(preview.selection_labels),
        register_due_date=document.due_next,
    )
    result = render_production_review_forms(ctx)
    return result.body, result.filename


def list_plans(
    db: Session,
    *,
    status: str | None = None,
) -> ReviewPlanListOut:
    today = site_today(dt.datetime.now(dt.UTC))
    stmt = (
        select(DocumentReviewPlan)
        .join(ControlledDocument, ControlledDocument.id == DocumentReviewPlan.document_id)
        .join(Department, Department.id == ControlledDocument.department_id)
        .where(Department.code == PRODUCTION_CODE)
        .options(
            joinedload(DocumentReviewPlan.document).joinedload(ControlledDocument.department)
        )
        .order_by(DocumentReviewPlan.updated_at.desc(), DocumentReviewPlan.id.desc())
    )
    if status:
        stmt = stmt.where(DocumentReviewPlan.status == status)
    plans = list(db.scalars(stmt).unique())
    return ReviewPlanListOut(plans=[_plan_out(db, plan, today=today) for plan in plans])


def planning_board(db: Session, *, board_filter: str = "all") -> ReviewPlanBoardOut:
    """Consolidated Production planning queue."""
    today = site_today(dt.datetime.now(dt.UTC))
    docs = list(
        db.scalars(
            select(ControlledDocument)
            .join(Department, Department.id == ControlledDocument.department_id)
            .where(
                Department.code == PRODUCTION_CODE,
                ControlledDocument.status == "active",
            )
            .options(joinedload(ControlledDocument.department))
            .order_by(ControlledDocument.document_number)
        ).unique()
    )
    open_plans = list(
        db.scalars(
            select(DocumentReviewPlan)
            .where(DocumentReviewPlan.status.in_(("draft", "ready")))
            .options(
                joinedload(DocumentReviewPlan.document).joinedload(ControlledDocument.department)
            )
        ).unique()
    )
    plan_by_doc = {plan.document_id: plan for plan in open_plans}
    open_reviews = {
        row.document_id: row
        for row in db.scalars(
            select(DocumentReview).where(DocumentReview.status.in_(OPEN_REVIEW_STATUSES))
        )
    }
    coordinator_ids = {plan.coordinator_user_id for plan in open_plans}
    coordinator_ids.update(
        review.assigned_reviewer_user_id for review in open_reviews.values()
    )
    names = people.display_names(db, list(coordinator_ids))

    rows: list[ReviewPlanBoardRowOut] = []
    counts = {
        "due_14": 0,
        "due_30": 0,
        "overdue": 0,
        "unplanned": 0,
        "draft": 0,
        "ready": 0,
        "active_reviews": 0,
    }

    for document in docs:
        compliance = review_compliance(document.due_next, today=today)
        days_until, days_overdue = _days(document.due_next, today)
        if compliance == "overdue":
            counts["overdue"] += 1
        elif days_until is not None and days_until <= 14:
            counts["due_14"] += 1
        if days_until is not None and days_until <= 30:
            counts["due_30"] += 1

        open_review = open_reviews.get(document.id)
        plan = plan_by_doc.get(document.id)

        if open_review is not None:
            counts["active_reviews"] += 1
            row = ReviewPlanBoardRowOut(
                key=f"review:{open_review.id}",
                kind="active_review",
                document_id=document.id,
                document_number=document.document_number,
                document_title=document.title,
                due_next=document.due_next,
                review_compliance=compliance,
                review_compliance_label=REVIEW_COMPLIANCE_LABELS.get(compliance, compliance),
                days_until_due=days_until,
                days_overdue=days_overdue,
                sharepoint_url=document.sharepoint_url,
                plan_id=plan.id if plan and plan.activated_review_id == open_review.id else None,
                coordinator_user_id=open_review.assigned_reviewer_user_id,
                coordinator_name=names.get(open_review.assigned_reviewer_user_id),
                tentative_due_date=open_review.due_date,
                packet_status="forms_ready",
                packet_status_label="Official forms ready",
                open_review_id=open_review.id,
                open_review_status=open_review.status,
                primary_action="open_review",
                primary_action_label="Open Review",
            )
            if board_filter in {"all", "active_reviews"}:
                rows.append(row)
            continue

        if plan is not None:
            preview = _preview_or_empty(db, selection_from_plan(plan))
            counts[plan.status] = counts.get(plan.status, 0) + 1
            row = ReviewPlanBoardRowOut(
                key=f"plan:{plan.id}",
                kind="plan",
                document_id=document.id,
                document_number=document.document_number,
                document_title=document.title,
                due_next=document.due_next,
                review_compliance=compliance,
                review_compliance_label=REVIEW_COMPLIANCE_LABELS.get(compliance, compliance),
                days_until_due=days_until,
                days_overdue=days_overdue,
                sharepoint_url=document.sharepoint_url,
                plan_id=plan.id,
                plan_status=plan.status,
                plan_status_label=PLAN_STATUS_LABELS.get(plan.status, plan.status),
                tentative_assignment_date=plan.tentative_assignment_date,
                tentative_due_date=plan.tentative_due_date,
                coordinator_user_id=plan.coordinator_user_id,
                coordinator_name=names.get(plan.coordinator_user_id),
                selection_labels=preview.selection_labels,
                proposed_reviewer_count=preview.unique_employee_count,
                packet_status="planning_preview",
                packet_status_label="Planning preview available",
                primary_action="start_review" if plan.status == "ready" else "edit_plan",
                primary_action_label="Start Review" if plan.status == "ready" else "Edit Plan",
            )
            if board_filter == "all" or board_filter == plan.status:
                rows.append(row)
            continue

        counts["unplanned"] += 1
        row = ReviewPlanBoardRowOut(
            key=f"doc:{document.id}",
            kind="unplanned",
            document_id=document.id,
            document_number=document.document_number,
            document_title=document.title,
            due_next=document.due_next,
            review_compliance=compliance,
            review_compliance_label=REVIEW_COMPLIANCE_LABELS.get(compliance, compliance),
            days_until_due=days_until,
            days_overdue=days_overdue,
            sharepoint_url=document.sharepoint_url,
            packet_status="unplanned",
            packet_status_label="No plan yet",
            primary_action="create_plan",
            primary_action_label="Plan Review",
        )
        include = board_filter == "all" or board_filter == "unplanned"
        if board_filter == "due_14":
            include = days_until is not None and days_until <= 14 and compliance != "overdue"
        elif board_filter == "due_30":
            include = days_until is not None and days_until <= 30 and compliance != "overdue"
        elif board_filter == "overdue":
            include = compliance == "overdue"
        if include:
            rows.append(row)

    if board_filter in {"due_14", "due_30", "overdue"}:
        rebuilt: list[ReviewPlanBoardRowOut] = []
        for document in docs:
            if open_reviews.get(document.id):
                continue
            compliance = review_compliance(document.due_next, today=today)
            days_until, days_overdue = _days(document.due_next, today)
            match = False
            if board_filter == "overdue":
                match = compliance == "overdue"
            elif board_filter == "due_14":
                match = days_until is not None and days_until <= 14 and compliance != "overdue"
            elif board_filter == "due_30":
                match = days_until is not None and days_until <= 30 and compliance != "overdue"
            if not match:
                continue
            plan = plan_by_doc.get(document.id)
            if plan is not None:
                preview = _preview_or_empty(db, selection_from_plan(plan))
                rebuilt.append(
                    ReviewPlanBoardRowOut(
                        key=f"plan:{plan.id}",
                        kind="plan",
                        document_id=document.id,
                        document_number=document.document_number,
                        document_title=document.title,
                        due_next=document.due_next,
                        review_compliance=compliance,
                        review_compliance_label=REVIEW_COMPLIANCE_LABELS.get(
                            compliance, compliance
                        ),
                        days_until_due=days_until,
                        days_overdue=days_overdue,
                        sharepoint_url=document.sharepoint_url,
                        plan_id=plan.id,
                        plan_status=plan.status,
                        plan_status_label=PLAN_STATUS_LABELS.get(plan.status, plan.status),
                        tentative_assignment_date=plan.tentative_assignment_date,
                        tentative_due_date=plan.tentative_due_date,
                        coordinator_user_id=plan.coordinator_user_id,
                        coordinator_name=names.get(plan.coordinator_user_id),
                        selection_labels=preview.selection_labels,
                        proposed_reviewer_count=preview.unique_employee_count,
                        packet_status="planning_preview",
                        packet_status_label="Planning preview available",
                        primary_action="edit_plan",
                        primary_action_label="Edit Plan",
                    )
                )
            else:
                rebuilt.append(
                    ReviewPlanBoardRowOut(
                        key=f"doc:{document.id}",
                        kind="unplanned",
                        document_id=document.id,
                        document_number=document.document_number,
                        document_title=document.title,
                        due_next=document.due_next,
                        review_compliance=compliance,
                        review_compliance_label=REVIEW_COMPLIANCE_LABELS.get(
                            compliance, compliance
                        ),
                        days_until_due=days_until,
                        days_overdue=days_overdue,
                        sharepoint_url=document.sharepoint_url,
                        packet_status="unplanned",
                        packet_status_label="No plan yet",
                        primary_action="create_plan",
                        primary_action_label="Plan Review",
                    )
                )
        rows = rebuilt

    return ReviewPlanBoardOut(rows=rows, counts=counts)
