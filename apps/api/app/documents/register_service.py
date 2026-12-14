"""Controlled-document register (DOCCTRL-030)."""

from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.audit.recorder import AuditChange, record_changes
from app.documents import notifications as document_notifications
from app.documents.models import ControlledDocument, Department, DocumentClassification
from app.documents.reference import (
    DEFAULT_DOCUMENT_SOURCE,
    DEFAULT_DOCUMENT_STATUS,
    DEFAULT_DOCUMENT_TYPE,
    DEFAULT_METADATA_VERIFICATION_STATUS,
    DEFAULT_REVIEW_FREQUENCY_UNIT,
    DOCUMENT_SOURCES,
    DOCUMENT_STATUSES,
    DOCUMENT_TYPES,
    DUE_SOON_DAYS,
    MAX_ARCHIVE_REASON,
    MAX_DOCUMENT_NOTES,
    MAX_DOCUMENT_NUMBER,
    MAX_DOCUMENT_OWNER,
    MAX_DOCUMENT_REVISION,
    MAX_DOCUMENT_TITLE,
    MAX_SCHEDULE_CHANGE_REASON,
    MAX_SHAREPOINT_URL,
    MAX_SOURCE_ID,
    METADATA_ISSUE_LABELS,
    METADATA_VERIFICATION_STATUSES,
    NONSTANDARD_DOCUMENT_NUMBERS,
    REVIEW_COMPLIANCE_LABELS,
    REVIEW_FREQUENCY_UNITS,
    DepartmentScope,
    ReviewComplianceCode,
    format_revision_display,
)
from app.documents.review_schedule import format_frequency_label
from app.documents.schemas import (
    ControlledDocumentArchive,
    ControlledDocumentConfirmMetadata,
    ControlledDocumentCreate,
    ControlledDocumentListOut,
    ControlledDocumentOut,
    ControlledDocumentRestore,
    ControlledDocumentUpdate,
    DocumentStatusFilter,
    ReviewComplianceFilter,
)
from app.documents.service import Actor
from app.safety.site_calendar import site_today

ENTITY_TYPE = "documents.controlled_document"


class DocumentRuleError(ValueError):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


class DocumentNotFoundError(LookupError):
    pass


class DocumentConflictError(RuntimeError):
    def __init__(self, current: ControlledDocumentOut) -> None:
        super().__init__("edit_conflict")
        self.current = current


def normalize_document_number(value: str) -> str:
    number = re.sub(r"\s+", " ", value.strip())
    if not number:
        raise DocumentRuleError(
            "document_number_required",
            "Enter a document number.",
            field="documentNumber",
        )
    if len(number) > MAX_DOCUMENT_NUMBER:
        raise DocumentRuleError(
            "document_number_too_long",
            f"Keep the document number under {MAX_DOCUMENT_NUMBER} characters.",
            field="documentNumber",
        )
    return number


def normalize_document_number_key(value: str) -> str:
    return normalize_document_number(value).casefold()


def is_nonstandard_document_number(value: str) -> bool:
    return normalize_document_number_key(value) in NONSTANDARD_DOCUMENT_NUMBERS


def normalize_title_key(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).casefold()


def review_compliance(due_next: dt.date | None, *, today: dt.date) -> ReviewComplianceCode:
    """Derived review status; never persisted."""
    if due_next is None:
        return "unscheduled"
    delta = (due_next - today).days
    if delta < 0:
        return "overdue"
    if delta <= DUE_SOON_DAYS:
        return "due_soon"
    return "current"


def validate_sharepoint_url(value: str | None) -> str | None:
    if value is None:
        return None
    url = value.strip()
    if not url:
        return None
    if len(url) > MAX_SHAREPOINT_URL:
        raise DocumentRuleError(
            "sharepoint_url_too_long",
            f"Keep the SharePoint URL under {MAX_SHAREPOINT_URL} characters.",
            field="sharepointUrl",
        )
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise DocumentRuleError(
            "sharepoint_url_invalid",
            "SharePoint URL must be an https:// link.",
            field="sharepointUrl",
        )
    return url


def _entity_key(document_id: int) -> str:
    return f"controlled-documents/{document_id}"


def _collapse(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def _normalize_title(value: str) -> str:
    text = _collapse(value)
    if not text:
        raise DocumentRuleError("title_required", "Enter a title.", field="title")
    if len(text) > MAX_DOCUMENT_TITLE:
        raise DocumentRuleError(
            "title_too_long",
            f"Keep the title under {MAX_DOCUMENT_TITLE} characters.",
            field="title",
        )
    return text


def _normalize_revision(value: str | None) -> str | None:
    """Normalize revision. Blank/None stays NULL (Not Verified). Never invent."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > MAX_DOCUMENT_REVISION:
        raise DocumentRuleError(
            "revision_too_long",
            f"Keep the revision under {MAX_DOCUMENT_REVISION} characters.",
            field="revision",
        )
    return text


def _normalize_owner(value: str) -> str:
    text = _collapse(value)
    if not text:
        raise DocumentRuleError(
            "document_owner_required",
            "Enter a document owner.",
            field="documentOwner",
        )
    if len(text) > MAX_DOCUMENT_OWNER:
        raise DocumentRuleError(
            "document_owner_too_long",
            f"Keep the document owner under {MAX_DOCUMENT_OWNER} characters.",
            field="documentOwner",
        )
    return text


def _normalize_type(value: str) -> str:
    code = value.strip().casefold()
    if code not in DOCUMENT_TYPES:
        raise DocumentRuleError(
            "document_type_invalid",
            "Select a valid document type.",
            field="documentType",
        )
    return code


def _normalize_status(value: str, *, allow_archived: bool = False) -> str:
    code = value.strip().casefold()
    if code not in DOCUMENT_STATUSES:
        raise DocumentRuleError("status_invalid", "Select a valid status.", field="status")
    if code == "archived" and not allow_archived:
        raise DocumentRuleError(
            "status_invalid",
            "Use Archive to archive a document.",
            field="status",
        )
    return code


def _normalize_source(value: str) -> str:
    code = value.strip().casefold()
    if code not in DOCUMENT_SOURCES:
        raise DocumentRuleError("source_invalid", "Select a valid source.", field="source")
    return code


def _normalize_source_id(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > MAX_SOURCE_ID:
        raise DocumentRuleError(
            "source_id_too_long",
            f"Keep the source id under {MAX_SOURCE_ID} characters.",
            field="sourceId",
        )
    return text


def _normalize_notes(value: str | None) -> str | None:
    """Document-level notes. Preserves line breaks; distinct from review findings."""
    if value is None:
        return None
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    if len(text) > MAX_DOCUMENT_NOTES:
        raise DocumentRuleError(
            "notes_too_long",
            f"Keep document notes under {MAX_DOCUMENT_NOTES} characters.",
            field="notes",
        )
    return text


def _normalize_reason(value: str, *, field: str, max_len: int) -> str:
    text = _collapse(value)
    if not text:
        raise DocumentRuleError(
            "reason_required",
            "Enter a reason.",
            field=field,
        )
    if len(text) > max_len:
        raise DocumentRuleError(
            "reason_too_long",
            f"Keep the reason under {max_len} characters.",
            field=field,
        )
    return text


def _department(db: Session, department_id: int, *, require_active: bool) -> Department:
    row = db.get(Department, department_id)
    if row is None:
        raise DocumentRuleError(
            "department_not_found",
            "Select a department.",
            field="departmentId",
        )
    if require_active and not row.active:
        raise DocumentRuleError(
            "department_inactive",
            "Select an active department.",
            field="departmentId",
        )
    return row


def _classification(
    db: Session, classification_id: int | None, *, require_active: bool
) -> DocumentClassification | None:
    if classification_id is None:
        return None
    row = db.get(DocumentClassification, classification_id)
    if row is None:
        raise DocumentRuleError(
            "classification_not_found",
            "Select a classification.",
            field="classificationId",
        )
    if require_active and not row.active:
        raise DocumentRuleError(
            "classification_inactive",
            "Select an active classification.",
            field="classificationId",
        )
    return row


def _normalize_frequency_unit(value: str | None) -> str:
    code = (value or DEFAULT_REVIEW_FREQUENCY_UNIT).strip().casefold()
    if code not in REVIEW_FREQUENCY_UNITS:
        raise DocumentRuleError(
            "review_frequency_unit_invalid",
            "Select days, months, or years for the review frequency.",
            field="reviewFrequencyUnit",
        )
    return code


def _snapshot(row: ControlledDocument) -> dict[str, Any]:
    return {
        "id": row.id,
        "document_number": row.document_number,
        "document_number_key": row.document_number_key,
        "title": row.title,
        "document_type": row.document_type,
        "department_id": row.department_id,
        "classification_id": row.classification_id,
        "revision": row.revision,
        "revision_effective_date": (
            row.revision_effective_date.isoformat() if row.revision_effective_date else None
        ),
        "review_frequency_days": row.review_frequency_days,
        "review_frequency_unit": row.review_frequency_unit,
        "due_next": row.due_next.isoformat() if row.due_next else None,
        "last_completed_on": (
            row.last_completed_on.isoformat() if row.last_completed_on else None
        ),
        "document_owner": row.document_owner,
        "sharepoint_url": row.sharepoint_url,
        "notes": row.notes,
        "status": row.status,
        "source": row.source,
        "source_id": row.source_id,
        "metadata_verification_status": row.metadata_verification_status,
        "metadata_issues": list(row.metadata_issues or []),
        "metadata_verified_at": (
            row.metadata_verified_at.isoformat() if row.metadata_verified_at else None
        ),
        "metadata_verified_by": row.metadata_verified_by,
        "requires_secondary_approval": row.requires_secondary_approval,
        "version": row.version,
        "archived_at": row.archived_at.isoformat() if row.archived_at else None,
        "archived_by": row.archived_by,
        "archive_reason": row.archive_reason,
    }


def _metadata_issue_labels(issues: list[str] | None) -> list[str]:
    labels: list[str] = []
    for code in issues or []:
        labels.append(METADATA_ISSUE_LABELS.get(code, code.replace("_", " ")))
    return labels


def _normalize_metadata_status(value: str | None) -> str:
    if value is None or not str(value).strip():
        return DEFAULT_METADATA_VERIFICATION_STATUS
    code = str(value).strip().casefold()
    if code not in METADATA_VERIFICATION_STATUSES:
        raise DocumentRuleError(
            "metadata_verification_status_invalid",
            "Choose a valid metadata verification status.",
            field="metadataVerificationStatus",
        )
    return code


def _normalize_metadata_issues(values: list[str] | None) -> list[str]:
    if not values:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        code = str(raw).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        cleaned.append(code)
    return cleaned


def _out(row: ControlledDocument, *, today: dt.date) -> ControlledDocumentOut:
    dept = row.department
    classification = row.classification
    unit = row.review_frequency_unit or DEFAULT_REVIEW_FREQUENCY_UNIT
    compliance = review_compliance(row.due_next, today=today)
    meta_status = row.metadata_verification_status or DEFAULT_METADATA_VERIFICATION_STATUS
    issues = list(row.metadata_issues or [])
    return ControlledDocumentOut(
        id=row.id,
        document_number=row.document_number,
        title=row.title,
        document_type=row.document_type,
        document_type_label=DOCUMENT_TYPES.get(row.document_type, row.document_type),
        department_id=row.department_id,
        department_code=dept.code,
        department_name=dept.name,
        classification_id=row.classification_id,
        classification_code=classification.code if classification else None,
        classification_name=classification.name if classification else None,
        revision=row.revision,
        revision_label=format_revision_display(row.revision),
        revision_effective_date=row.revision_effective_date,
        review_frequency_days=row.review_frequency_days,
        review_frequency_unit=unit,  # type: ignore[arg-type]
        review_frequency_label=format_frequency_label(row.review_frequency_days, unit),
        due_next=row.due_next,
        last_completed_on=row.last_completed_on,
        document_owner=row.document_owner,
        sharepoint_url=row.sharepoint_url,
        notes=row.notes,
        status=row.status,
        status_label=DOCUMENT_STATUSES[row.status],
        source=row.source,
        source_id=row.source_id,
        metadata_verification_status=meta_status,
        metadata_verification_status_label=METADATA_VERIFICATION_STATUSES.get(
            meta_status, meta_status
        ),
        metadata_issues=issues,
        metadata_issue_labels=_metadata_issue_labels(issues),
        metadata_verified_at=row.metadata_verified_at,
        metadata_verified_by=row.metadata_verified_by,
        requires_secondary_approval=row.requires_secondary_approval,
        version=row.version,
        review_compliance=compliance,
        review_compliance_label=REVIEW_COMPLIANCE_LABELS[compliance],
        archived_at=row.archived_at,
        archive_reason=row.archive_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _audit(
    db: Session,
    *,
    actor: Actor,
    change_set_id: uuid.UUID,
    action: str,
    row: ControlledDocument,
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
                entity_key=_entity_key(row.id),
                old_value=old_value,
                new_value=new_value,
            )
        ],
    )


def _touch(row: ControlledDocument, actor: Actor) -> None:
    row.version += 1
    row.updated_at = actor.now
    row.updated_by = actor.actor_id


def _locked(db: Session, document_id: int, version: int) -> ControlledDocument:
    # Lock the register row alone. joinedload + FOR UPDATE makes Postgres reject
    # FOR UPDATE on the nullable side of the department outer join.
    row = db.get(ControlledDocument, document_id, with_for_update=True)
    if row is None:
        raise DocumentNotFoundError(document_id)
    if row.version != version:
        raise DocumentConflictError(_out(row, today=site_today(dt.datetime.now(dt.UTC))))
    return row


def _assert_unique(
    db: Session,
    *,
    department_id: int,
    document_type: str,
    number_key: str,
    title: str,
    exclude_id: int | None = None,
) -> None:
    statement = select(ControlledDocument.id).where(
        ControlledDocument.department_id == department_id,
        ControlledDocument.document_type == document_type,
        ControlledDocument.document_number_key == number_key,
    )
    if number_key in NONSTANDARD_DOCUMENT_NUMBERS:
        # Multiple N/A (and similar) rows are allowed; block same title only.
        statement = statement.where(
            func.lower(func.btrim(ControlledDocument.title)) == normalize_title_key(title)
        )
    if exclude_id is not None:
        statement = statement.where(ControlledDocument.id != exclude_id)
    if db.scalar(statement) is not None:
        raise DocumentRuleError(
            "document_number_duplicate",
            "A document with this number already exists for the department and type."
            if number_key not in NONSTANDARD_DOCUMENT_NUMBERS
            else "A document with this nonstandard number and title already exists "
            "for the department and type.",
            field="documentNumber",
        )


def list_controlled_documents(
    db: Session,
    *,
    q: str | None = None,
    department_id: int | None = None,
    department_scope: DepartmentScope = "all",
    document_type: str | None = None,
    classification_id: int | None = None,
    review_compliance_filter: ReviewComplianceFilter = "all",
    status: DocumentStatusFilter = "active",
    today: dt.date | None = None,
) -> ControlledDocumentListOut:
    from app.documents.department_scope import apply_department_scope

    as_of = today or site_today(dt.datetime.now(dt.UTC))
    soon = as_of + dt.timedelta(days=DUE_SOON_DAYS)
    statement = (
        select(ControlledDocument)
        .options(
            joinedload(ControlledDocument.department),
            joinedload(ControlledDocument.classification),
        )
        .join(Department)
    )

    if status == "active":
        statement = statement.where(ControlledDocument.status == "active")
    elif status == "draft":
        statement = statement.where(ControlledDocument.status == "draft")
    elif status == "inactive":
        statement = statement.where(ControlledDocument.status == "inactive")
    elif status == "archived":
        statement = statement.where(ControlledDocument.status == "archived")
    # "all" → no status filter

    statement = apply_department_scope(statement, department_scope=department_scope)
    if department_id is not None:
        statement = statement.where(ControlledDocument.department_id == department_id)
    if document_type:
        statement = statement.where(ControlledDocument.document_type == document_type)
    if classification_id is not None:
        statement = statement.where(ControlledDocument.classification_id == classification_id)

    text = q.strip() if q else ""
    if text:
        pattern = f"%{text}%"
        statement = statement.where(
            or_(
                ControlledDocument.document_number.ilike(pattern),
                ControlledDocument.title.ilike(pattern),
                ControlledDocument.document_owner.ilike(pattern),
            )
        )

    if review_compliance_filter == "unscheduled":
        statement = statement.where(ControlledDocument.due_next.is_(None))
    elif review_compliance_filter == "overdue":
        statement = statement.where(ControlledDocument.due_next < as_of)
    elif review_compliance_filter == "due_soon":
        statement = statement.where(
            ControlledDocument.due_next.is_not(None),
            ControlledDocument.due_next >= as_of,
            ControlledDocument.due_next <= soon,
        )
    elif review_compliance_filter == "current":
        statement = statement.where(ControlledDocument.due_next > soon)

    compliance_rank = case(
        (ControlledDocument.due_next.is_(None), 3),
        (ControlledDocument.due_next < as_of, 0),
        (ControlledDocument.due_next <= soon, 1),
        else_=2,
    )
    statement = statement.order_by(
        compliance_rank,
        ControlledDocument.due_next.asc().nulls_last(),
        ControlledDocument.document_number,
        ControlledDocument.id,
    )
    rows = list(db.scalars(statement).unique())
    return ControlledDocumentListOut(documents=[_out(row, today=as_of) for row in rows])


def get_controlled_document(db: Session, document_id: int) -> ControlledDocumentOut:
    row = db.get(
        ControlledDocument,
        document_id,
        options=(
            joinedload(ControlledDocument.department),
            joinedload(ControlledDocument.classification),
        ),
    )
    if row is None:
        raise DocumentNotFoundError(document_id)
    return _out(row, today=site_today(dt.datetime.now(dt.UTC)))


def create_controlled_document(
    db: Session, request: ControlledDocumentCreate, actor: Actor
) -> ControlledDocumentOut:
    number = normalize_document_number(request.document_number)
    number_key = normalize_document_number_key(number)
    title = _normalize_title(request.title)
    document_type = _normalize_type(request.document_type or DEFAULT_DOCUMENT_TYPE)
    revision = _normalize_revision(request.revision)
    owner = _normalize_owner(request.document_owner)
    url = validate_sharepoint_url(request.sharepoint_url)
    notes = _normalize_notes(request.notes)
    status = _normalize_status(request.status or DEFAULT_DOCUMENT_STATUS)
    source = _normalize_source(request.source or DEFAULT_DOCUMENT_SOURCE)
    source_id = _normalize_source_id(request.source_id)
    frequency_unit = _normalize_frequency_unit(request.review_frequency_unit)
    department = _department(db, request.department_id, require_active=True)
    classification = _classification(
        db, request.classification_id, require_active=True
    )
    _assert_unique(
        db,
        department_id=department.id,
        document_type=document_type,
        number_key=number_key,
        title=title,
    )

    metadata_status = _normalize_metadata_status(request.metadata_verification_status)
    metadata_issues = _normalize_metadata_issues(request.metadata_issues)
    if metadata_issues and metadata_status == "verified":
        metadata_status = "needs_verification"
    if metadata_status == "needs_verification" and not metadata_issues and request.metadata_issues is None:
        # Explicit needs_verification without issues is allowed for imports that
        # only flagged verification; keep empty list.
        pass
    row = ControlledDocument(
        document_number=number,
        document_number_key=number_key,
        title=title,
        document_type=document_type,
        department_id=department.id,
        classification_id=classification.id if classification else None,
        revision=revision,
        revision_effective_date=request.revision_effective_date,
        review_frequency_days=request.review_frequency_days,
        review_frequency_unit=frequency_unit,
        due_next=request.due_next,
        last_completed_on=request.last_completed_on,
        document_owner=owner,
        sharepoint_url=url,
        notes=notes,
        status=status,
        source=source,
        source_id=source_id,
        metadata_verification_status=metadata_status,
        metadata_issues=metadata_issues,
        metadata_verified_at=actor.now if metadata_status == "verified" else None,
        metadata_verified_by=actor.actor_id if metadata_status == "verified" else None,
        requires_secondary_approval=bool(request.requires_secondary_approval),
        version=1,
        created_at=actor.now,
        created_by=actor.actor_id,
        updated_at=actor.now,
        updated_by=actor.actor_id,
    )
    row.department = department
    row.classification = classification
    db.add(row)
    change_set = uuid.uuid4()
    try:
        db.flush()
    except IntegrityError as error:
        raise DocumentRuleError(
            "document_number_duplicate",
            "A document with this number already exists for the department and type.",
            field="documentNumber",
        ) from error
    _audit(
        db,
        actor=actor,
        change_set_id=change_set,
        action="create",
        row=row,
        old_value=None,
        new_value=_snapshot(row),
    )
    db.flush()
    return _out(row, today=site_today(actor.now))


def update_controlled_document(
    db: Session, document_id: int, request: ControlledDocumentUpdate, actor: Actor
) -> ControlledDocumentOut:
    row = _locked(db, document_id, request.version)
    if row.status == "archived":
        raise DocumentRuleError(
            "document_archived",
            "Restore the document before editing metadata.",
            field="status",
        )

    number = normalize_document_number(request.document_number)
    number_key = normalize_document_number_key(number)
    title = _normalize_title(request.title)
    document_type = _normalize_type(request.document_type)
    revision = _normalize_revision(request.revision)
    owner = _normalize_owner(request.document_owner)
    url = validate_sharepoint_url(request.sharepoint_url)
    status = _normalize_status(request.status)
    frequency_unit = _normalize_frequency_unit(request.review_frequency_unit)
    department = _department(
        db,
        request.department_id,
        require_active=request.department_id != row.department_id,
    )
    classification = _classification(
        db,
        request.classification_id,
        require_active=(
            request.classification_id is not None
            and request.classification_id != row.classification_id
        ),
    )

    if request.due_next != row.due_next:
        if not request.schedule_change_reason or not request.schedule_change_reason.strip():
            raise DocumentRuleError(
                "schedule_change_reason_required",
                "Enter a reason when changing the next review due date.",
                field="scheduleChangeReason",
            )
        _normalize_reason(
            request.schedule_change_reason,
            field="scheduleChangeReason",
            max_len=MAX_SCHEDULE_CHANGE_REASON,
        )

    _assert_unique(
        db,
        department_id=department.id,
        document_type=document_type,
        number_key=number_key,
        title=title,
        exclude_id=row.id,
    )

    old = _snapshot(row)
    row.document_number = number
    row.document_number_key = number_key
    row.title = title
    row.document_type = document_type
    row.department_id = department.id
    row.classification_id = classification.id if classification else None
    row.revision = revision
    row.revision_effective_date = request.revision_effective_date
    row.review_frequency_days = request.review_frequency_days
    row.review_frequency_unit = frequency_unit
    row.due_next = request.due_next
    row.last_completed_on = request.last_completed_on
    row.document_owner = owner
    row.sharepoint_url = url
    if "notes" in request.model_fields_set:
        row.notes = _normalize_notes(request.notes)
    row.status = status
    row.requires_secondary_approval = bool(request.requires_secondary_approval)
    if request.confirm_metadata_verification:
        _apply_metadata_verified(row, actor=actor)
    _touch(row, actor)
    new = _snapshot(row)
    if old == new:
        return _out(row, today=site_today(actor.now))

    change_set = uuid.uuid4()
    audit_new = dict(new)
    if request.due_next != (
        dt.date.fromisoformat(old["due_next"]) if old["due_next"] else None
    ):
        audit_new["schedule_change_reason"] = (
            request.schedule_change_reason.strip() if request.schedule_change_reason else None
        )
    _audit(
        db,
        actor=actor,
        change_set_id=change_set,
        action="update",
        row=row,
        old_value=old,
        new_value=audit_new,
    )
    db.flush()
    db.refresh(row, attribute_names=["department"])
    return _out(row, today=site_today(actor.now))


def confirm_document_metadata(
    db: Session,
    document_id: int,
    request: ControlledDocumentConfirmMetadata,
    actor: Actor,
) -> ControlledDocumentOut:
    """Mark import metadata as verified. Does not change review compliance."""
    row = _locked(db, document_id, request.version)
    if row.status == "archived":
        raise DocumentRuleError(
            "document_archived",
            "Restore the document before confirming metadata.",
            field="status",
        )
    if row.metadata_verification_status == "verified" and not row.metadata_issues:
        return _out(row, today=site_today(actor.now))
    old = _snapshot(row)
    _apply_metadata_verified(row, actor=actor)
    _touch(row, actor)
    new = _snapshot(row)
    new["metadata_verification_confirmed"] = True
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        row=row,
        old_value=old,
        new_value=new,
    )
    db.flush()
    db.refresh(row, attribute_names=["department"])
    return _out(row, today=site_today(actor.now))


def mark_document_metadata_needs_verification(
    db: Session,
    document_id: int,
    *,
    metadata_issues: list[str],
    actor: Actor,
) -> ControlledDocumentOut:
    """Set Needs Verification after an exception-approved import update."""
    row = db.get(ControlledDocument, document_id)
    if row is None:
        raise DocumentNotFoundError(document_id)
    old = _snapshot(row)
    row.metadata_verification_status = "needs_verification"
    row.metadata_issues = _normalize_metadata_issues(metadata_issues)
    row.metadata_verified_at = None
    row.metadata_verified_by = None
    _touch(row, actor)
    new = _snapshot(row)
    new["metadata_verification_flagged"] = True
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        row=row,
        old_value=old,
        new_value=new,
    )
    db.flush()
    db.refresh(row, attribute_names=["department", "classification"])
    return _out(row, today=site_today(actor.now))


def _apply_metadata_verified(row: ControlledDocument, *, actor: Actor) -> None:
    row.metadata_verification_status = "verified"
    row.metadata_issues = []
    row.metadata_verified_at = actor.now
    row.metadata_verified_by = actor.actor_id


def archive_controlled_document(
    db: Session, document_id: int, request: ControlledDocumentArchive, actor: Actor
) -> ControlledDocumentOut:
    row = _locked(db, document_id, request.version)
    if row.status == "archived":
        return _out(row, today=site_today(actor.now))
    reason = _normalize_reason(
        request.reason, field="reason", max_len=MAX_ARCHIVE_REASON
    )
    old = _snapshot(row)
    row.status = "archived"
    row.archived_at = actor.now
    row.archived_by = actor.actor_id
    row.archive_reason = reason
    _touch(row, actor)
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        row=row,
        old_value=old,
        new_value=_snapshot(row),
    )
    document_notifications.notify_document_archived(db, document=row, actor=actor)
    db.flush()
    return _out(row, today=site_today(actor.now))


def restore_controlled_document(
    db: Session, document_id: int, request: ControlledDocumentRestore, actor: Actor
) -> ControlledDocumentOut:
    row = _locked(db, document_id, request.version)
    if row.status != "archived":
        return _out(row, today=site_today(actor.now))
    old = _snapshot(row)
    row.status = "active"
    row.archived_at = None
    row.archived_by = None
    row.archive_reason = None
    _touch(row, actor)
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        row=row,
        old_value=old,
        new_value=_snapshot(row),
    )
    db.flush()
    return _out(row, today=site_today(actor.now))
