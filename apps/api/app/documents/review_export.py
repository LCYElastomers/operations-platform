"""Review PDF export orchestration: load, render, audit (DOCCTRL-060)."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy.orm import Session, joinedload

from app.audit.recorder import AuditChange, record_changes
from app.auth import people
from app.core.authorization import UserPrincipal
from app.documents.models import ControlledDocument, DocumentReview
from app.documents.review_pdf import ReviewPdfResult, ReviewPdfType, render_review_pdf
from app.documents.review_service import ReviewNotFoundError

ENTITY_TYPE = "core.report_export"


def render_review_pdf_export(
    db: Session,
    review_id: int,
    pdf_type: ReviewPdfType,
    principal: UserPrincipal,
) -> ReviewPdfResult:
    """Load the review and render the PDF. Does not write audit events."""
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
    return render_review_pdf(review, pdf_type, names=names)


def audit_review_pdf_export(
    audit_db: Session,
    *,
    review_id: int,
    pdf_type: ReviewPdfType,
    principal: UserPrincipal,
    result: ReviewPdfResult,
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
