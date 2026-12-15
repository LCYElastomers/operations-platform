"""Document Control review packet template configuration (admin)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.recorder import AuditChange, record_changes
from app.documents.models import ReviewPacketTemplate
from app.documents.production_review_pdf import (
    MAX_EXTRA_FEEDBACK_PAGES,
    PacketTemplateSettings,
    ProductionFormContext,
    ProductionPdfResult,
    default_packet_template_settings,
    render_production_review_forms,
    sample_preview_assignees,
)
from app.documents.schemas import (
    ReviewPacketTemplateOut,
    ReviewPacketTemplateUpdate,
)
from app.documents.service import Actor

ENTITY = "documents.review_packet_template"
PRODUCTION_CODE = "production"


class PacketTemplateNotFoundError(LookupError):
    pass


class PacketTemplateRuleError(ValueError):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


def _settings_from_row(row: ReviewPacketTemplate) -> PacketTemplateSettings:
    return PacketTemplateSettings(
        packet_title=row.packet_title,
        review_instructions=row.review_instructions,
        show_shift=row.show_shift,
        show_employee_name=row.show_employee_name,
        show_employee_number=row.show_employee_number,
        show_signature=row.show_signature,
        show_completion_date=row.show_completion_date,
        feedback_entries_per_page=row.feedback_entries_per_page,
        default_extra_feedback_pages=row.default_extra_feedback_pages,
        show_moc_section=row.show_moc_section,
        show_rfc_field=row.show_rfc_field,
        show_moc_number_field=row.show_moc_number_field,
        show_training_id_field=row.show_training_id_field,
    )


def _out(row: ReviewPacketTemplate) -> ReviewPacketTemplateOut:
    return ReviewPacketTemplateOut(
        id=row.id,
        code=row.code,
        packet_title=row.packet_title,
        review_instructions=row.review_instructions,
        show_shift=row.show_shift,
        show_employee_name=row.show_employee_name,
        show_employee_number=row.show_employee_number,
        show_signature=row.show_signature,
        show_completion_date=row.show_completion_date,
        feedback_entries_per_page=row.feedback_entries_per_page,
        default_extra_feedback_pages=row.default_extra_feedback_pages,
        show_moc_section=row.show_moc_section,
        show_rfc_field=row.show_rfc_field,
        show_moc_number_field=row.show_moc_number_field,
        show_training_id_field=row.show_training_id_field,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


def _snapshot(row: ReviewPacketTemplate) -> dict[str, Any]:
    return {
        "id": row.id,
        "code": row.code,
        "packet_title": row.packet_title,
        "review_instructions": row.review_instructions,
        "show_shift": row.show_shift,
        "show_employee_name": row.show_employee_name,
        "show_employee_number": row.show_employee_number,
        "show_signature": row.show_signature,
        "show_completion_date": row.show_completion_date,
        "feedback_entries_per_page": row.feedback_entries_per_page,
        "default_extra_feedback_pages": row.default_extra_feedback_pages,
        "show_moc_section": row.show_moc_section,
        "show_rfc_field": row.show_rfc_field,
        "show_moc_number_field": row.show_moc_number_field,
        "show_training_id_field": row.show_training_id_field,
    }


def _ensure_columns(request: ReviewPacketTemplateUpdate) -> None:
    columns = [
        request.show_shift,
        request.show_employee_name,
        request.show_employee_number,
        request.show_signature,
        request.show_completion_date,
    ]
    if not any(columns):
        raise PacketTemplateRuleError(
            "columns_required",
            "Select at least one employee acknowledgment column.",
            field="showEmployeeName",
        )
    if not request.show_employee_name and not request.show_employee_number:
        raise PacketTemplateRuleError(
            "identity_column_required",
            "Show employee name and/or employee number so assignees can be identified.",
            field="showEmployeeName",
        )


def get_production_template(db: Session) -> ReviewPacketTemplateOut:
    row = db.scalar(
        select(ReviewPacketTemplate).where(ReviewPacketTemplate.code == PRODUCTION_CODE)
    )
    if row is None:
        raise PacketTemplateNotFoundError(PRODUCTION_CODE)
    return _out(row)


def load_production_settings(db: Session) -> PacketTemplateSettings:
    """Settings for live packet generation. Falls back to built-in defaults."""
    row = db.scalar(
        select(ReviewPacketTemplate).where(ReviewPacketTemplate.code == PRODUCTION_CODE)
    )
    if row is None:
        return default_packet_template_settings()
    return _settings_from_row(row)


def update_production_template(
    db: Session, request: ReviewPacketTemplateUpdate, actor: Actor
) -> ReviewPacketTemplateOut:
    _ensure_columns(request)
    row = db.scalar(
        select(ReviewPacketTemplate)
        .where(ReviewPacketTemplate.code == PRODUCTION_CODE)
        .with_for_update()
    )
    if row is None:
        raise PacketTemplateNotFoundError(PRODUCTION_CODE)

    title = request.packet_title.strip()
    if not title:
        raise PacketTemplateRuleError(
            "packet_title_required",
            "Packet title is required.",
            field="packetTitle",
        )
    instructions = (request.review_instructions or "").strip() or None
    if instructions is not None and len(instructions) > 2000:
        raise PacketTemplateRuleError(
            "review_instructions_too_long",
            "Review instructions are too long.",
            field="reviewInstructions",
        )
    if not (1 <= request.feedback_entries_per_page <= 20):
        raise PacketTemplateRuleError(
            "feedback_entries_invalid",
            "Feedback entries per page must be between 1 and 20.",
            field="feedbackEntriesPerPage",
        )
    if not (0 <= request.default_extra_feedback_pages <= MAX_EXTRA_FEEDBACK_PAGES):
        raise PacketTemplateRuleError(
            "extra_feedback_invalid",
            f"Additional feedback pages must be between 0 and {MAX_EXTRA_FEEDBACK_PAGES}.",
            field="defaultExtraFeedbackPages",
        )

    old = _snapshot(row)
    row.packet_title = title
    row.review_instructions = instructions
    row.show_shift = request.show_shift
    row.show_employee_name = request.show_employee_name
    row.show_employee_number = request.show_employee_number
    row.show_signature = request.show_signature
    row.show_completion_date = request.show_completion_date
    row.feedback_entries_per_page = request.feedback_entries_per_page
    row.default_extra_feedback_pages = request.default_extra_feedback_pages
    row.show_moc_section = request.show_moc_section
    row.show_rfc_field = request.show_rfc_field
    row.show_moc_number_field = request.show_moc_number_field
    row.show_training_id_field = request.show_training_id_field
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    new = _snapshot(row)
    if old != new:
        record_changes(
            db,
            actor_id=actor.actor_id,
            change_set_id=uuid.uuid4(),
            occurred_at=actor.now,
            changes=[
                AuditChange(
                    action="update",
                    entity_type=ENTITY,
                    entity_key=PRODUCTION_CODE,
                    old_value=old,
                    new_value=new,
                )
            ],
        )
    db.flush()
    return _out(row)


def reset_production_template_to_defaults(
    db: Session, *, confirm: bool, actor: Actor
) -> ReviewPacketTemplateOut:
    if not confirm:
        raise PacketTemplateRuleError(
            "confirmation_required",
            "Set confirm=true to reset saved template settings to defaults.",
            field="confirm",
        )
    defaults = default_packet_template_settings()
    return update_production_template(
        db,
        ReviewPacketTemplateUpdate(
            packet_title=defaults.packet_title,
            review_instructions=defaults.review_instructions,
            show_shift=defaults.show_shift,
            show_employee_name=defaults.show_employee_name,
            show_employee_number=defaults.show_employee_number,
            show_signature=defaults.show_signature,
            show_completion_date=defaults.show_completion_date,
            feedback_entries_per_page=defaults.feedback_entries_per_page,
            default_extra_feedback_pages=defaults.default_extra_feedback_pages,
            show_moc_section=defaults.show_moc_section,
            show_rfc_field=defaults.show_rfc_field,
            show_moc_number_field=defaults.show_moc_number_field,
            show_training_id_field=defaults.show_training_id_field,
        ),
        actor,
    )


def settings_from_update(request: ReviewPacketTemplateUpdate) -> PacketTemplateSettings:
    _ensure_columns(request)
    return PacketTemplateSettings(
        packet_title=request.packet_title.strip(),
        review_instructions=(request.review_instructions or "").strip() or None,
        show_shift=request.show_shift,
        show_employee_name=request.show_employee_name,
        show_employee_number=request.show_employee_number,
        show_signature=request.show_signature,
        show_completion_date=request.show_completion_date,
        feedback_entries_per_page=request.feedback_entries_per_page,
        default_extra_feedback_pages=request.default_extra_feedback_pages,
        show_moc_section=request.show_moc_section,
        show_rfc_field=request.show_rfc_field,
        show_moc_number_field=request.show_moc_number_field,
        show_training_id_field=request.show_training_id_field,
    )


def render_template_preview_pdf(
    *,
    settings: PacketTemplateSettings,
    extra_feedback_pages: int | None = None,
) -> ProductionPdfResult:
    """Standalone SAMPLE PDF. Does not create reviews or assignments."""
    extra = (
        settings.default_extra_feedback_pages
        if extra_feedback_pages is None
        else extra_feedback_pages
    )
    ctx = ProductionFormContext(
        document_number="SAMPLE-SOP-0001",
        document_title="SAMPLE TEMPLATE PREVIEW - Solvent Purification T-7511 Normal Operation",
        revision="SAMPLE",
        date_issued=dt.date.today(),
        date_due=dt.date.today() + dt.timedelta(days=7),
        round_number=1,
        assignees=sample_preview_assignees(),
        extra_feedback_pages=extra,
        template=settings,
        is_sample=True,
    )
    return render_production_review_forms(ctx)
