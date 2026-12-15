"""Review PDF export orchestration: load, render, audit (DOCCTRL-060)."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.audit.recorder import AuditChange, record_changes
from app.auth import people
from app.core.authorization import UserPrincipal
from app.documents.assignment_service import RoundNotFoundError
from app.documents.models import (
    ControlledDocument,
    DocumentReview,
    DocumentReviewRound,
    ReviewEmployeeAssignment,
    ReviewGroupAssignment,
)
from app.documents.reference import (
    REVIEW_ASSIGNMENT_STATUSES,
    REVIEW_ROUND_KINDS,
    REVIEW_ROUND_STATUSES,
)
from app.documents import packet_template_service
from app.documents.production_review_pdf import (
    MAX_EXTRA_FEEDBACK_PAGES,
    ProductionFormContext,
    ProductionPdfResult,
    dedupe_assignees,
    render_production_review_forms,
)
from app.documents.review_pdf import (
    ReviewPdfResult,
    ReviewPdfType,
    ReviewRoundPdfContext,
    render_review_pdf,
)
from app.documents.review_service import ReviewNotFoundError

ENTITY_TYPE = "core.report_export"


class ProductionFormsRoundRequiredError(ValueError):
    """Production forms require an employee review round."""

    def __init__(self) -> None:
        super().__init__("A review round is required to prepare production review forms.")
        self.error = "round_required"
        self.message = "A review round is required to prepare production review forms."


def _round_context(
    db: Session, review_id: int, round_id: int | None
) -> tuple[ReviewRoundPdfContext | None, int | None]:
    if round_id is not None:
        row = db.get(DocumentReviewRound, round_id)
        if row is None or row.review_id != review_id:
            raise RoundNotFoundError(round_id)
    else:
        row = db.scalar(
            select(DocumentReviewRound)
            .where(
                DocumentReviewRound.review_id == review_id,
                DocumentReviewRound.status == "open",
            )
            .limit(1)
        )
        if row is None:
            row = db.scalar(
                select(DocumentReviewRound)
                .where(DocumentReviewRound.review_id == review_id)
                .order_by(DocumentReviewRound.round_number.desc())
                .limit(1)
            )
        if row is None:
            return None, None
    groups = list(
        db.scalars(
            select(ReviewGroupAssignment)
            .where(
                ReviewGroupAssignment.round_id == row.id,
                ReviewGroupAssignment.active.is_(True),
            )
            .order_by(ReviewGroupAssignment.group_name)
        )
    )
    employees = list(
        db.scalars(
            select(ReviewEmployeeAssignment)
            .where(ReviewEmployeeAssignment.round_id == row.id)
            .order_by(ReviewEmployeeAssignment.full_name, ReviewEmployeeAssignment.id)
        )
    )
    context = ReviewRoundPdfContext(
        round_number=row.round_number,
        kind_label=REVIEW_ROUND_KINDS.get(row.kind, row.kind),
        status_label=REVIEW_ROUND_STATUSES.get(row.status, row.status),
        assignment_date=row.assignment_date,
        due_date=row.due_date,
        groups=tuple(f"{group.group_code} — {group.group_name}" for group in groups),
        employees=tuple(
            (
                employee.full_name,
                REVIEW_ASSIGNMENT_STATUSES.get(employee.status, employee.status),
                employee.group_name or "Individual",
            )
            for employee in employees
        ),
        general_findings=row.general_findings,
        operator_feedback_summary=row.operator_feedback_summary,
        additional_notes=row.additional_notes,
        reviewer_notes=row.reviewer_notes,
    )
    explicit_round = row.round_number if round_id is not None else None
    return context, explicit_round


def _resolve_round(
    db: Session, review_id: int, round_id: int | None
) -> DocumentReviewRound:
    if round_id is not None:
        row = db.get(DocumentReviewRound, round_id)
        if row is None or row.review_id != review_id:
            raise RoundNotFoundError(round_id)
        return row
    row = db.scalar(
        select(DocumentReviewRound)
        .where(
            DocumentReviewRound.review_id == review_id,
            DocumentReviewRound.status == "open",
        )
        .limit(1)
    )
    if row is None:
        row = db.scalar(
            select(DocumentReviewRound)
            .where(DocumentReviewRound.review_id == review_id)
            .order_by(DocumentReviewRound.round_number.desc())
            .limit(1)
        )
    if row is None:
        raise ProductionFormsRoundRequiredError()
    return row


def render_production_forms_export(
    db: Session,
    review_id: int,
    principal: UserPrincipal,
    *,
    round_id: int | None = None,
    extra_feedback_pages: int = 0,
) -> ProductionPdfResult:
    """Render printable Production cover + feedback forms from a round snapshot."""
    del principal
    review = db.get(
        DocumentReview,
        review_id,
        options=(joinedload(DocumentReview.document),),
    )
    if review is None:
        raise ReviewNotFoundError(review_id)
    document = review.document
    if document is None:
        document = db.get(ControlledDocument, review.document_id)
    if document is None:
        raise ReviewNotFoundError(review_id)

    review_round = _resolve_round(db, review_id, round_id)
    employees = list(
        db.scalars(
            select(ReviewEmployeeAssignment)
            .where(ReviewEmployeeAssignment.round_id == review_round.id)
            .order_by(ReviewEmployeeAssignment.id)
        )
    )
    assignees = dedupe_assignees(
        [
            (
                row.employee_id,
                row.shift,
                row.full_name,
                row.employee_number,
            )
            for row in employees
        ]
    )
    groups = list(
        db.scalars(
            select(ReviewGroupAssignment)
            .where(
                ReviewGroupAssignment.round_id == review_round.id,
                ReviewGroupAssignment.active.is_(True),
            )
            .order_by(ReviewGroupAssignment.id)
        )
    )
    group_labels = tuple(
        f"{row.group_name} ({row.group_code})" if row.group_code else row.group_name
        for row in groups
    )
    coordinator_name = people.display_names(db, [review.assigned_reviewer_user_id]).get(
        review.assigned_reviewer_user_id
    ) or review.assigned_reviewer_user_id
    template = packet_template_service.load_production_settings(db)
    # Prefer explicit request; otherwise use the approved template default.
    requested = max(0, min(int(extra_feedback_pages), MAX_EXTRA_FEEDBACK_PAGES))
    extra = (
        requested
        if extra_feedback_pages > 0
        else max(0, min(int(template.default_extra_feedback_pages), MAX_EXTRA_FEEDBACK_PAGES))
    )
    ctx = ProductionFormContext(
        document_number=document.document_number,
        document_title=document.title,
        revision=document.revision,
        date_issued=review_round.assignment_date,
        date_due=review_round.due_date,
        round_number=review_round.round_number,
        assignees=assignees,
        extra_feedback_pages=extra,
        template=template,
        is_sample=False,
        coordinator_name=coordinator_name,
        assigned_groups=group_labels,
        register_due_date=document.due_next,
    )
    return render_production_review_forms(ctx)


def render_review_pdf_export(
    db: Session,
    review_id: int,
    pdf_type: ReviewPdfType,
    principal: UserPrincipal,
    *,
    round_id: int | None = None,
    extra_feedback_pages: int = 0,
) -> ReviewPdfResult:
    """Load the review and render the PDF. Does not write audit events."""
    if pdf_type == "production-forms":
        production = render_production_forms_export(
            db,
            review_id,
            principal,
            round_id=round_id,
            extra_feedback_pages=extra_feedback_pages,
        )
        return ReviewPdfResult(
            body=production.body,
            filename=production.filename,
            is_draft=False,
        )
    if pdf_type == "complete-packet":
        from app.documents import packet_evidence_service

        if round_id is None:
            raise packet_evidence_service.PacketEvidenceError(
                "round_required",
                "A review round is required to assemble the complete packet.",
                field="roundId",
            )
        complete = packet_evidence_service.render_complete_packet(
            db,
            review_id=review_id,
            round_id=round_id,
            principal=principal,
            extra_feedback_pages=extra_feedback_pages,
        )
        return ReviewPdfResult(
            body=complete.body,
            filename=complete.filename,
            is_draft=False,
        )

    del principal  # authenticated caller; kept for a stable export signature
    review = db.get(
        DocumentReview,
        review_id,
        options=(
            joinedload(DocumentReview.document).joinedload(ControlledDocument.department),
            joinedload(DocumentReview.actions),
        ),
    )
    if review is None:
        raise ReviewNotFoundError(review_id)

    actor_ids: list[str | None] = [
        review.assigned_reviewer_user_id,
        review.signed_off_by,
        review.secondary_approver,
    ]
    for action in review.actions:
        actor_ids.append(action.resolved_by)
    names = people.display_names(db, actor_ids)
    round_packet, filename_round = _round_context(db, review_id, round_id)
    return render_review_pdf(
        review,
        pdf_type,
        names=names,
        round_packet=round_packet,
        filename_round_number=filename_round,
    )


def audit_review_pdf_export(
    audit_db: Session,
    *,
    review_id: int,
    pdf_type: ReviewPdfType,
    principal: UserPrincipal,
    result: ReviewPdfResult,
    round_id: int | None = None,
    extra_feedback_pages: int = 0,
) -> None:
    """Record a successful review-PDF export. Caller commits the session."""
    now = dt.datetime.now(dt.UTC)
    report_key = f"document-review-{pdf_type}"
    record_changes(
        audit_db,
        actor_id=principal.actor_id,
        change_set_id=uuid.uuid4(),
        occurred_at=now,
        changes=[
            AuditChange(
                action="create",
                entity_type=ENTITY_TYPE,
                entity_key=f"{report_key}:pdf",
                old_value=None,
                new_value={
                    "event": "REPORT_EXPORTED",
                    "actorUserId": principal.actor_id,
                    "reportKey": report_key,
                    "module": "Document Control",
                    "format": "pdf",
                    "period": f"review:{review_id}",
                    "filters": [
                        f"reviewId: {review_id}",
                        f"type: {pdf_type}",
                        f"draft: {result.is_draft}",
                        *([f"roundId: {round_id}"] if round_id is not None else []),
                        *(
                            [f"extraFeedbackPages: {extra_feedback_pages}"]
                            if pdf_type in {"production-forms", "complete-packet"}
                            else []
                        ),
                    ],
                    "exportedAt": now.isoformat(),
                },
            )
        ],
    )


def export_review_pdf(
    db: Session,
    review_id: int,
    pdf_type: ReviewPdfType,
    principal: UserPrincipal,
    *,
    audit_db: Session,
) -> ReviewPdfResult:
    """Render then audit (legacy combined helper for callers that own both sessions)."""
    result = render_review_pdf_export(db, review_id, pdf_type, principal)
    audit_review_pdf_export(
        audit_db,
        review_id=review_id,
        pdf_type=pdf_type,
        principal=principal,
        result=result,
    )
    audit_db.commit()
    return result
