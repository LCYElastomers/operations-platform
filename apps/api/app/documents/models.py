"""Document Control ORM models.

DOCCTRL-010 created the department catalog. DOCCTRL-020 adds optional
description for administration. DOCCTRL-030 adds the controlled-document
register. DOCCTRL-040 adds review cycles and required-change actions.
DOCCTRL-065C adds workbook import approvals, runs, and row lineage.
DOCCTRL-085 adds the review employee roster and assignment groups.
DOCCTRL-086 adds review group assignments and frozen employee assignment rows.
Review rounds attach those snapshots to one cycle so follow-up passes keep
their own assignees, dates, and feedback without rewriting earlier rounds.
DOCCTRL-090 makes controlled_documents.revision nullable (unverified).
Exception-approved imports make review_frequency_days nullable and add
metadata verification fields separate from review compliance.
"""

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.documents.reference import (
    CLASSIFICATION_CODE_PATTERN,
    DEPARTMENT_CODE_PATTERN,
    DOCUMENT_SOURCES,
    DOCUMENT_STATUSES,
    DOCUMENT_TYPES,
    ASSIGNMENT_NOTIFICATION_STATUSES,
    EMPLOYEE_EMAIL_ORIGINS,
    EMPLOYEE_SOURCE_SYSTEMS,
    MAX_ARCHIVE_REASON,
    MAX_CLASSIFICATION_DESCRIPTION,
    MAX_DEPARTMENT_DESCRIPTION,
    MAX_DOCUMENT_NOTES,
    MAX_DOCUMENT_NUMBER,
    MAX_DOCUMENT_OWNER,
    MAX_DOCUMENT_REVISION,
    MAX_DOCUMENT_TITLE,
    MAX_EMPLOYEE_EMAIL,
    MAX_EMPLOYEE_FIRST_NAME,
    MAX_EMPLOYEE_FULL_NAME,
    MAX_EMPLOYEE_LAST_NAME,
    MAX_EMPLOYEE_NUMBER,
    MAX_EMPLOYEE_ORGANIZATION,
    MAX_EXCUSED_REASON,
    MAX_EXTERNAL_SOURCE_ID,
    MAX_FUNCTIONAL_AREA,
    MAX_RESOLUTION_NOTES,
    MAX_REVIEW_ACTION_TEXT,
    MAX_REVIEW_GROUP_DESCRIPTION,
    MAX_REVIEW_GROUP_NAME,
    MAX_REVIEW_NOTES,
    MAX_SHAREPOINT_URL,
    MAX_SOURCE_ID,
    METADATA_VERIFICATION_STATUSES,
    REVIEW_ACTION_STATUSES,
    REVIEW_ASSIGNMENT_STATUSES,
    REVIEW_FREQUENCY_UNITS,
    REVIEW_GROUP_CODE_PATTERN,
    REVIEW_GROUP_FUNCTIONS,
    REVIEW_OUTCOMES,
    REVIEW_ROUND_KINDS,
    REVIEW_ROUND_STATUSES,
    REVIEW_SHIFTS,
    REVIEW_STATUSES,
)

DOCUMENTS_SCHEMA = "documents"


def _in(column: str, values: object) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"  # type: ignore[arg-type]


def _text(column: str, length: int, *, optional: bool = False) -> str:
    rule = f"btrim({column}) <> '' AND char_length({column}) <= {length}"
    return f"{column} IS NULL OR ({rule})" if optional else rule


class Department(Base):
    """Owning department for controlled documents.

    Rows are never hard-deleted while history may reference them; deactivate
    with ``active=false`` instead. Codes are immutable after create. New
    departments can be added later without schema changes.
    """

    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint(f"code ~ '{DEPARTMENT_CODE_PATTERN}'", name="code"),
        CheckConstraint(
            "name = btrim(name) AND name <> '' AND char_length(name) <= 200",
            name="name",
        ),
        CheckConstraint(
            "description IS NULL OR ("
            "description = btrim(description) AND description <> '' "
            f"AND char_length(description) <= {MAX_DEPARTMENT_DESCRIPTION})",
            name="description",
        ),
        CheckConstraint("display_order >= 0", name="display_order"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    controlled_documents: Mapped[list["ControlledDocument"]] = relationship(
        back_populates="department"
    )


class DocumentClassification(Base):
    """Configurable document classification (workbook alignment).

    Soft-deactivate with ``active=false``; codes are immutable after create.
    """

    __tablename__ = "document_classifications"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint(f"code ~ '{CLASSIFICATION_CODE_PATTERN}'", name="code"),
        CheckConstraint(
            "name = btrim(name) AND name <> '' AND char_length(name) <= 200",
            name="name",
        ),
        CheckConstraint(
            "description IS NULL OR ("
            "description = btrim(description) AND description <> '' "
            f"AND char_length(description) <= {MAX_CLASSIFICATION_DESCRIPTION})",
            name="description",
        ),
        CheckConstraint("display_order >= 0", name="display_order"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    controlled_documents: Mapped[list["ControlledDocument"]] = relationship(
        back_populates="classification"
    )


class ControlledDocument(Base):
    """Master register row for a controlled document.

    Document numbers are preserved as entered (trimmed). Uniqueness is enforced
    per department + document type on the normalized key. Review compliance is
    derived on read from ``due_next`` and is never stored. Soft-archive via
    ``status='archived'`` plus archive columns; never hard-delete.

    ``review_frequency_days`` stores the interval count for the unit in
    ``review_frequency_unit`` (days, months, or years). Document owners are
    free-text names and need not be application users. Revision remains text so
    labels such as ``New`` are preserved.
    """

    __tablename__ = "controlled_documents"
    __table_args__ = (
        # Standard numbers stay unique per department + type. Approved
        # nonstandard keys such as ``n/a`` are excluded so multiple N/A rows
        # can exist; application rules still block accidental title duplicates.
        Index(
            "uq_controlled_documents_dept_type_number_standard",
            "department_id",
            "document_type",
            "document_number_key",
            unique=True,
            postgresql_where=text("document_number_key <> 'n/a'"),
        ),
        CheckConstraint(
            _text("document_number", MAX_DOCUMENT_NUMBER), name="document_number"
        ),
        CheckConstraint(
            _text("document_number_key", MAX_DOCUMENT_NUMBER),
            name="document_number_key",
        ),
        CheckConstraint(_text("title", MAX_DOCUMENT_TITLE), name="title"),
        CheckConstraint(_in("document_type", DOCUMENT_TYPES), name="document_type"),
        CheckConstraint(
            _text("revision", MAX_DOCUMENT_REVISION, optional=True), name="revision"
        ),
        CheckConstraint(
            "review_frequency_days IS NULL OR review_frequency_days >= 1",
            name="review_frequency_days",
        ),
        CheckConstraint(
            _in("review_frequency_unit", REVIEW_FREQUENCY_UNITS),
            name="review_frequency_unit",
        ),
        CheckConstraint(
            _text("document_owner", MAX_DOCUMENT_OWNER), name="document_owner"
        ),
        CheckConstraint(
            _text("sharepoint_url", MAX_SHAREPOINT_URL, optional=True),
            name="sharepoint_url",
        ),
        CheckConstraint(
            "sharepoint_url IS NULL OR sharepoint_url ~* '^https://'",
            name="sharepoint_url_https",
        ),
        CheckConstraint(
            _text("notes", MAX_DOCUMENT_NOTES, optional=True),
            name="notes",
        ),
        CheckConstraint(_in("status", DOCUMENT_STATUSES), name="status"),
        CheckConstraint(_in("source", DOCUMENT_SOURCES), name="source"),
        CheckConstraint(_text("source_id", MAX_SOURCE_ID, optional=True), name="source_id"),
        CheckConstraint(
            _in("metadata_verification_status", METADATA_VERIFICATION_STATUSES),
            name="metadata_verification_status",
        ),
        CheckConstraint("version >= 1", name="version"),
        CheckConstraint(
            "(archived_at IS NULL) = (archive_reason IS NULL)",
            name="archive_reason",
        ),
        CheckConstraint(
            _text("archive_reason", MAX_ARCHIVE_REASON, optional=True),
            name="archive_reason_text",
        ),
        CheckConstraint(
            "(status = 'archived') = (archived_at IS NOT NULL)",
            name="archived_status",
        ),
        Index("ix_controlled_documents_department_id", "department_id"),
        Index("ix_controlled_documents_status", "status"),
        Index("ix_controlled_documents_due_next", "due_next"),
        Index("ix_controlled_documents_document_type", "document_type"),
        Index("ix_controlled_documents_classification_id", "classification_id"),
        Index(
            "ix_controlled_documents_metadata_verification_status",
            "metadata_verification_status",
        ),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_number: Mapped[str] = mapped_column(Text, nullable=False)
    document_number_key: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    document_type: Mapped[str] = mapped_column(Text, nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.departments.id"), nullable=False
    )
    classification_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_classifications.id")
    )
    revision: Mapped[str | None] = mapped_column(Text)
    revision_effective_date: Mapped[dt.date | None] = mapped_column(Date)
    review_frequency_days: Mapped[int | None] = mapped_column(Integer)
    review_frequency_unit: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'days'")
    )
    due_next: Mapped[dt.date | None] = mapped_column(Date)
    last_completed_on: Mapped[dt.date | None] = mapped_column(Date)
    document_owner: Mapped[str] = mapped_column(Text, nullable=False)
    sharepoint_url: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'manual'"))
    source_id: Mapped[str | None] = mapped_column(Text)
    metadata_verification_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'verified'")
    )
    metadata_issues: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    metadata_verified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    metadata_verified_by: Mapped[str | None] = mapped_column(Text)
    requires_secondary_approval: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    archived_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by: Mapped[str | None] = mapped_column(Text)
    archive_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    department: Mapped[Department] = relationship(back_populates="controlled_documents")
    classification: Mapped[DocumentClassification | None] = relationship(
        back_populates="controlled_documents"
    )
    reviews: Mapped[list["DocumentReview"]] = relationship(back_populates="document")


class DocumentReview(Base):
    """One controlled-document review cycle.

    At most one non-completed review may exist per document (partial unique
    index). Completed cycles are immutable through normal application paths.
    """

    __tablename__ = "document_reviews"
    __table_args__ = (
        CheckConstraint(_in("status", REVIEW_STATUSES), name="status"),
        CheckConstraint(
            "outcome IS NULL OR " + _in("outcome", REVIEW_OUTCOMES),
            name="outcome",
        ),
        CheckConstraint(
            "frequency_days_snapshot IS NULL OR frequency_days_snapshot >= 1",
            name="frequency_days_snapshot",
        ),
        CheckConstraint(
            _in("frequency_unit_snapshot", REVIEW_FREQUENCY_UNITS),
            name="frequency_unit_snapshot",
        ),
        CheckConstraint("version >= 1", name="version"),
        CheckConstraint(
            _text("general_findings", MAX_REVIEW_NOTES, optional=True),
            name="general_findings",
        ),
        CheckConstraint(
            _text("operator_feedback_summary", MAX_REVIEW_NOTES, optional=True),
            name="operator_feedback_summary",
        ),
        CheckConstraint(
            _text("additional_notes", MAX_REVIEW_NOTES, optional=True),
            name="additional_notes",
        ),
        CheckConstraint(
            _text("reviewer_notes", MAX_REVIEW_NOTES, optional=True),
            name="reviewer_notes",
        ),
        CheckConstraint(
            _text("revision_at_sign_off", MAX_DOCUMENT_REVISION, optional=True),
            name="revision_at_sign_off",
        ),
        Index("ix_document_reviews_document_id", "document_id"),
        Index("ix_document_reviews_status", "status"),
        Index("ix_document_reviews_due_date", "due_date"),
        Index("ix_document_reviews_assigned_reviewer", "assigned_reviewer_user_id"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.controlled_documents.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'scheduled'")
    )
    assigned_reviewer_user_id: Mapped[str] = mapped_column(Text, nullable=False)
    due_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    frequency_days_snapshot: Mapped[int | None] = mapped_column(Integer)
    frequency_unit_snapshot: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'days'")
    )
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(Text)
    general_findings: Mapped[str | None] = mapped_column(Text)
    operator_feedback_summary: Mapped[str | None] = mapped_column(Text)
    additional_notes: Mapped[str | None] = mapped_column(Text)
    reviewer_notes: Mapped[str | None] = mapped_column(Text)
    revision_at_sign_off: Mapped[str | None] = mapped_column(Text)
    revision_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    signed_off_by: Mapped[str | None] = mapped_column(Text)
    signed_off_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    requires_secondary_approval: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    secondary_approver: Mapped[str | None] = mapped_column(Text)
    secondary_approved_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    document: Mapped[ControlledDocument] = relationship(back_populates="reviews")
    actions: Mapped[list["DocumentReviewAction"]] = relationship(
        back_populates="review", cascade="all, delete-orphan"
    )
    group_assignments: Mapped[list["ReviewGroupAssignment"]] = relationship(
        back_populates="review"
    )
    employee_assignments: Mapped[list["ReviewEmployeeAssignment"]] = relationship(
        back_populates="review"
    )
    rounds: Mapped[list["DocumentReviewRound"]] = relationship(back_populates="review")


class DocumentReviewAction(Base):
    """Required change captured during a review cycle."""

    __tablename__ = "document_review_actions"
    __table_args__ = (
        CheckConstraint(_in("status", REVIEW_ACTION_STATUSES), name="status"),
        CheckConstraint(_text("description", MAX_REVIEW_ACTION_TEXT), name="description"),
        CheckConstraint(
            _text("existing_wording", MAX_REVIEW_ACTION_TEXT, optional=True),
            name="existing_wording",
        ),
        CheckConstraint(
            _text("proposed_change", MAX_REVIEW_ACTION_TEXT, optional=True),
            name="proposed_change",
        ),
        CheckConstraint(
            _text("reason_for_change", MAX_REVIEW_ACTION_TEXT, optional=True),
            name="reason_for_change",
        ),
        CheckConstraint(
            _text("resolution_notes", MAX_RESOLUTION_NOTES, optional=True),
            name="resolution_notes",
        ),
        Index("ix_document_review_actions_review_id", "review_id"),
        Index("ix_document_review_actions_status", "status"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    review_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    existing_wording: Mapped[str | None] = mapped_column(Text)
    proposed_change: Mapped[str | None] = mapped_column(Text)
    reason_for_change: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'open'"))
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    review: Mapped[DocumentReview] = relationship(back_populates="actions")


IMPORT_APPROVAL_STATUSES = ("pending", "used", "expired", "invalidated")
IMPORT_RUN_STATUSES = ("applied", "failed", "nothing_to_apply")
IMPORT_ROW_OUTCOMES = ("created", "updated", "skipped", "rejected", "excluded")


class DocumentImportApproval(Base):
    """Short-lived approval binding a workbook hash to import decisions.

    Workbook bytes are never stored. Execute must re-upload the same file and
    options; the server revalidates fingerprint before writing documents.
    """

    __tablename__ = "document_import_approvals"
    __table_args__ = (
        CheckConstraint(_in("status", IMPORT_APPROVAL_STATUSES), name="status"),
        CheckConstraint("source_sha256 ~ '^[0-9a-f]{64}$'", name="source_sha256"),
        CheckConstraint(
            "fingerprint_sha256 ~ '^[0-9a-f]{64}$'",
            name="fingerprint_sha256",
        ),
        CheckConstraint("btrim(source_file_name) <> ''", name="source_file_name"),
        CheckConstraint("btrim(source_worksheet) <> ''", name="source_worksheet"),
        CheckConstraint("btrim(created_by) <> ''", name="created_by"),
        CheckConstraint("expires_at > created_at", name="expires_at"),
        CheckConstraint("(status = 'used') = (used_at IS NOT NULL)", name="used"),
        Index("ix_document_import_approvals_status", "status"),
        Index("ix_document_import_approvals_created_at", "created_at"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    source_file_name: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    source_worksheet: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    fingerprint_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    approved_excel_rows: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    import_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class DocumentImportRun(Base):
    """Durable history of one approved workbook import execution."""

    __tablename__ = "document_import_runs"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_document_import_runs_run_id"),
        CheckConstraint(_in("status", IMPORT_RUN_STATUSES), name="status"),
        CheckConstraint("source_sha256 ~ '^[0-9a-f]{64}$'", name="source_sha256"),
        CheckConstraint("btrim(source_file_name) <> ''", name="source_file_name"),
        CheckConstraint("btrim(source_worksheet) <> ''", name="source_worksheet"),
        CheckConstraint("btrim(initiated_by) <> ''", name="initiated_by"),
        CheckConstraint("finished_at IS NOT NULL", name="finished_at"),
        CheckConstraint(
            "analyzed_count >= 0 AND created_count >= 0 AND updated_count >= 0 "
            "AND skipped_count >= 0 AND rejected_count >= 0",
            name="counts",
        ),
        CheckConstraint(
            "change_set_id IS NULL OR status IN ('applied', 'nothing_to_apply')",
            name="change_set",
        ),
        Index("ix_document_import_runs_started_at", "started_at"),
        Index("ix_document_import_runs_status", "status"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    approval_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_import_approvals.id")
    )
    source_file_name: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    source_worksheet: Mapped[str] = mapped_column(Text, nullable=False)
    initiated_by: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    analyzed_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_count: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_count: Mapped[int] = mapped_column(Integer, nullable=False)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False)
    rejected_count: Mapped[int] = mapped_column(Integer, nullable=False)
    messages: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    change_set_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    rows: Mapped[list["DocumentImportRunRow"]] = relationship(back_populates="run")


class DocumentImportRunRow(Base):
    """Per-workbook-row outcome and lineage for an import run."""

    __tablename__ = "document_import_run_rows"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "excel_row",
            name="uq_document_import_run_rows_run_excel_row",
        ),
        CheckConstraint(_in("outcome", IMPORT_ROW_OUTCOMES), name="outcome"),
        CheckConstraint("excel_row >= 1", name="excel_row"),
        Index("ix_document_import_run_rows_run_id", "run_id"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_import_runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    excel_row: Mapped[int] = mapped_column(Integer, nullable=False)
    disposition: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    document_id: Mapped[int | None] = mapped_column(BigInteger)
    document_number: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    matched_document_id: Mapped[int | None] = mapped_column(BigInteger)
    original_source_document_number: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str | None] = mapped_column(Text)
    lineage_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    run: Mapped[DocumentImportRun] = relationship(back_populates="rows")


class ReviewEmployee(Base):
    """Document Control review roster person (independent of application users).

    Designed for future OperatorHub / Mundy MOM sync via ``source_system`` +
    ``external_source_id`` without duplicating employees. Soft-deactivate only.
    DOCCTRL-086 can snapshot these rows onto review assignments.
    """

    __tablename__ = "review_employees"
    __table_args__ = (
        UniqueConstraint("employee_id", name="uq_review_employees_employee_id"),
        CheckConstraint(
            _text("full_name", MAX_EMPLOYEE_FULL_NAME),
            name="full_name",
        ),
        CheckConstraint(
            _text("first_name", MAX_EMPLOYEE_FIRST_NAME, optional=True),
            name="first_name",
        ),
        CheckConstraint(
            _text("last_name", MAX_EMPLOYEE_LAST_NAME, optional=True),
            name="last_name",
        ),
        CheckConstraint(
            _text("original_imported_name", MAX_EMPLOYEE_FULL_NAME, optional=True),
            name="original_imported_name",
        ),
        CheckConstraint(
            "name_origin IS NULL OR name_origin IN ('operatorhub', 'manual', 'parsed')",
            name="name_origin",
        ),
        CheckConstraint(
            "name_parse_status IS NULL OR name_parse_status IN ('ok', 'needs_review')",
            name="name_parse_status",
        ),
        CheckConstraint(
            _text("employee_number", MAX_EMPLOYEE_NUMBER, optional=True),
            name="employee_number",
        ),
        CheckConstraint(
            _text("employment_organization", MAX_EMPLOYEE_ORGANIZATION, optional=True),
            name="employment_organization",
        ),
        CheckConstraint(_in("source_system", EMPLOYEE_SOURCE_SYSTEMS), name="source_system"),
        CheckConstraint(
            _text("external_source_id", MAX_EXTERNAL_SOURCE_ID, optional=True),
            name="external_source_id",
        ),
        CheckConstraint(
            "shift IS NULL OR " + _in("shift", REVIEW_SHIFTS),
            name="shift",
        ),
        CheckConstraint(
            _text("functional_area", MAX_FUNCTIONAL_AREA, optional=True),
            name="functional_area",
        ),
        CheckConstraint(
            _text("email", MAX_EMPLOYEE_EMAIL, optional=True),
            name="email",
        ),
        CheckConstraint(
            "email_origin IS NULL OR " + _in("email_origin", EMPLOYEE_EMAIL_ORIGINS),
            name="email_origin",
        ),
        CheckConstraint(
            "(email IS NULL AND email_origin IS NULL) "
            "OR (email IS NOT NULL AND email_origin IS NOT NULL)",
            name="email_origin_pair",
        ),
        CheckConstraint(
            "(email_verified = false) OR (email IS NOT NULL)",
            name="email_verified_requires_email",
        ),
        Index("ix_review_employees_active", "active"),
        Index("ix_review_employees_source_system", "source_system"),
        Index("ix_review_employees_full_name", "full_name"),
        Index("ix_review_employees_first_name", "first_name"),
        Index("ix_review_employees_last_name", "last_name"),
        Index(
            "ix_review_employees_email",
            "email",
            postgresql_where=text("email IS NOT NULL"),
        ),
        Index(
            "uq_review_employees_source_external",
            "source_system",
            "external_source_id",
            unique=True,
            postgresql_where=text("external_source_id IS NOT NULL"),
        ),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    employee_number: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    first_name: Mapped[str | None] = mapped_column(Text)
    last_name: Mapped[str | None] = mapped_column(Text)
    original_imported_name: Mapped[str | None] = mapped_column(Text)
    name_origin: Mapped[str | None] = mapped_column(Text)
    name_parse_status: Mapped[str | None] = mapped_column(Text)
    employment_organization: Mapped[str | None] = mapped_column(Text)
    source_system: Mapped[str] = mapped_column(Text, nullable=False)
    external_source_id: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    shift: Mapped[str | None] = mapped_column(Text)
    functional_area: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    email_origin: Mapped[str | None] = mapped_column(Text)
    email_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    memberships: Mapped[list["ReviewGroupMember"]] = relationship(back_populates="employee")


class ReviewPacketTemplate(Base):
    """Singleton-style layout settings for printable Production review packets.

    Code ``production`` is the approved template used by live packet generation.
    Historical reviews and previously generated PDFs are not rewritten.
    """

    __tablename__ = "review_packet_templates"
    __table_args__ = (
        UniqueConstraint("code", name="uq_review_packet_templates_code"),
        CheckConstraint(r"code ~ '^[a-z][a-z0-9_]{0,31}$'", name="code"),
        CheckConstraint(
            "char_length(btrim(packet_title)) BETWEEN 1 AND 200",
            name="packet_title",
        ),
        CheckConstraint(
            "review_instructions IS NULL OR char_length(review_instructions) <= 2000",
            name="review_instructions",
        ),
        CheckConstraint(
            "feedback_entries_per_page BETWEEN 1 AND 20",
            name="feedback_entries_per_page",
        ),
        CheckConstraint(
            "default_extra_feedback_pages BETWEEN 0 AND 10",
            name="default_extra_feedback_pages",
        ),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    packet_title: Mapped[str] = mapped_column(Text, nullable=False)
    review_instructions: Mapped[str | None] = mapped_column(Text)
    show_shift: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    show_employee_name: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    show_employee_number: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    show_signature: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    show_completion_date: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    feedback_entries_per_page: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("11")
    )
    default_extra_feedback_pages: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    show_moc_section: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    show_rfc_field: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    show_moc_number_field: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    show_training_id_field: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)


class ReviewGroup(Base):
    """Configurable SOP review assignment group (shift × function).

    DOCCTRL-086 may assign one or more groups to a review and expand membership
    into individual employee assignments with a frozen snapshot.
    """

    __tablename__ = "review_groups"
    __table_args__ = (
        UniqueConstraint("code", name="uq_review_groups_code"),
        CheckConstraint(f"code ~ '{REVIEW_GROUP_CODE_PATTERN}'", name="code"),
        CheckConstraint(_text("name", MAX_REVIEW_GROUP_NAME), name="name"),
        CheckConstraint(_in("shift", REVIEW_SHIFTS), name="shift"),
        CheckConstraint(_in("function", REVIEW_GROUP_FUNCTIONS), name="function"),
        CheckConstraint(
            _text("description", MAX_REVIEW_GROUP_DESCRIPTION, optional=True),
            name="description",
        ),
        CheckConstraint("display_order >= 0", name="display_order"),
        Index("ix_review_groups_active", "active"),
        Index("ix_review_groups_shift_function", "shift", "function"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    shift: Mapped[str] = mapped_column(Text, nullable=False)
    function: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    description: Mapped[str | None] = mapped_column(Text)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    members: Mapped[list["ReviewGroupMember"]] = relationship(back_populates="group")


class ReviewGroupMember(Base):
    """Membership of a roster employee in a review group.

    Soft-remove only (``active=false``, ``left_at``). One row per
    group+employee; re-adding reactivates the same row for history continuity.
    """

    __tablename__ = "review_group_members"
    __table_args__ = (
        UniqueConstraint(
            "group_id",
            "employee_id",
            name="uq_review_group_members_group_employee",
        ),
        CheckConstraint(
            "(active = true AND left_at IS NULL) OR (active = false)",
            name="active_left",
        ),
        Index("ix_review_group_members_group_id", "group_id"),
        Index("ix_review_group_members_employee_id", "employee_id"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.review_groups.id"),
        nullable=False,
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.review_employees.id"),
        nullable=False,
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    joined_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    left_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    group: Mapped[ReviewGroup] = relationship(back_populates="members")
    employee: Mapped[ReviewEmployee] = relationship(back_populates="memberships")


class DocumentReviewRound(Base):
    """One employee review pass inside a document review cycle.

    Assignment rows stay on DOCCTRL-086 tables and point at a round. Closing a
    round freezes its snapshot and feedback. A follow-up round is a new row;
    it does not rewrite the earlier pass. The open round is the current
    required pass for final sign-off.
    """

    __tablename__ = "document_review_rounds"
    __table_args__ = (
        UniqueConstraint(
            "review_id",
            "round_number",
            name="uq_document_review_rounds_review_number",
        ),
        CheckConstraint("round_number >= 1", name="round_number"),
        CheckConstraint(_in("kind", REVIEW_ROUND_KINDS), name="kind"),
        CheckConstraint(_in("status", REVIEW_ROUND_STATUSES), name="status"),
        CheckConstraint(
            "(status = 'open' AND closed_at IS NULL) OR "
            "(status = 'closed' AND closed_at IS NOT NULL)",
            name="status_closed",
        ),
        CheckConstraint(
            _text("general_findings", MAX_REVIEW_NOTES, optional=True),
            name="general_findings",
        ),
        CheckConstraint(
            _text("operator_feedback_summary", MAX_REVIEW_NOTES, optional=True),
            name="operator_feedback_summary",
        ),
        CheckConstraint(
            _text("additional_notes", MAX_REVIEW_NOTES, optional=True),
            name="additional_notes",
        ),
        CheckConstraint(
            _text("reviewer_notes", MAX_REVIEW_NOTES, optional=True),
            name="reviewer_notes",
        ),
        Index("ix_document_review_rounds_review_id", "review_id"),
        Index("ix_document_review_rounds_status", "status"),
        Index(
            "uq_document_review_rounds_one_open",
            "review_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    review_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'open'"))
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    assignment_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    due_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    reused_from_round_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_review_rounds.id", ondelete="SET NULL"),
    )
    general_findings: Mapped[str | None] = mapped_column(Text)
    operator_feedback_summary: Mapped[str | None] = mapped_column(Text)
    additional_notes: Mapped[str | None] = mapped_column(Text)
    reviewer_notes: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    review: Mapped[DocumentReview] = relationship(back_populates="rounds")
    group_assignments: Mapped[list["ReviewGroupAssignment"]] = relationship(
        back_populates="review_round"
    )
    employee_assignments: Mapped[list["ReviewEmployeeAssignment"]] = relationship(
        back_populates="review_round"
    )
    sop_copy: Mapped["ReviewRoundSopCopy | None"] = relationship(
        back_populates="review_round", uselist=False
    )


class ReviewRoundSopCopy(Base):
    """Manually uploaded SOP copy retained as complete-packet evidence for one round.

    Binary files are stored under the configured evidence directory
    (``DOCUMENTS_EVIDENCE_DIR``). PostgreSQL keeps metadata and relative paths only.
    """

    __tablename__ = "review_round_sop_copies"
    __table_args__ = (
        UniqueConstraint("round_id", name="uq_review_round_sop_copies_round"),
        CheckConstraint(
            "char_length(btrim(original_filename)) BETWEEN 1 AND 255",
            name="original_filename",
        ),
        CheckConstraint("file_extension IN ('pdf', 'docx')", name="file_extension"),
        CheckConstraint("byte_size > 0", name="byte_size"),
        CheckConstraint("status IN ('ready', 'converting', 'failed')", name="status"),
        CheckConstraint("confirmed_current_copy = true", name="confirmed_current_copy"),
        Index("ix_review_round_sop_copies_review_id", "review_id"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    review_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    round_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_review_rounds.id", ondelete="CASCADE"),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    file_extension: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    confirmed_current_copy: Mapped[bool] = mapped_column(Boolean, nullable=False)
    user_confirmed_revision: Mapped[str | None] = mapped_column(Text)
    storage_relpath: Mapped[str] = mapped_column(Text, nullable=False)
    converted_pdf_relpath: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    uploaded_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    uploaded_by: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    review_round: Mapped[DocumentReviewRound] = relationship(back_populates="sop_copy")


class DocumentReviewPlan(Base):
    """Production SOP planned review (not a formal ``DocumentReview``).

    Draft/ready plans capture coordinator, dates, and proposed roster selection.
    Activation creates the formal review + Round 1 snapshots in one transaction.
    """

    __tablename__ = "document_review_plans"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'ready', 'active', 'canceled')",
            name="status",
        ),
        CheckConstraint(
            "char_length(btrim(coordinator_user_id)) BETWEEN 1 AND 64",
            name="coordinator_user_id",
        ),
        CheckConstraint(
            "tentative_due_date >= tentative_assignment_date",
            name="tentative_due_after_assignment",
        ),
        CheckConstraint(
            "(status = 'active' AND activated_at IS NOT NULL AND activated_review_id IS NOT NULL) "
            "OR (status <> 'active' AND activated_at IS NULL AND activated_review_id IS NULL)",
            name="activation_consistency",
        ),
        CheckConstraint(
            "planning_remarks IS NULL OR char_length(btrim(planning_remarks)) BETWEEN 1 AND 5000",
            name="planning_remarks",
        ),
        Index("ix_document_review_plans_document_id", "document_id"),
        Index("ix_document_review_plans_status", "status"),
        Index("ix_document_review_plans_activated_review_id", "activated_review_id"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.controlled_documents.id"),
        nullable=False,
    )
    coordinator_user_id: Mapped[str] = mapped_column(Text, nullable=False)
    tentative_assignment_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    tentative_due_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    selection: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    planning_remarks: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    activated_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    activated_review_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_reviews.id")
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    document: Mapped[ControlledDocument] = relationship()


class ReviewGroupAssignment(Base):
    """Group assigned to one review round with a frozen group snapshot.

    Soft-remove only. Expanding membership creates
    ``ReviewEmployeeAssignment`` rows; later group membership changes do not
    rewrite those historical rows. The same group may be assigned again on a
    later round.
    """

    __tablename__ = "review_group_assignments"
    __table_args__ = (
        UniqueConstraint(
            "round_id",
            "group_id",
            name="uq_review_group_assignments_round_group",
        ),
        CheckConstraint("btrim(group_code) <> ''", name="group_code"),
        CheckConstraint("btrim(group_name) <> ''", name="group_name"),
        CheckConstraint(_in("shift", REVIEW_SHIFTS), name="shift"),
        CheckConstraint(_in("function", REVIEW_GROUP_FUNCTIONS), name="function"),
        CheckConstraint(
            "(active = true AND removed_at IS NULL AND removed_by IS NULL) "
            "OR (active = false AND removed_at IS NOT NULL)",
            name="active_removed",
        ),
        Index("ix_review_group_assignments_review_id", "review_id"),
        Index("ix_review_group_assignments_round_id", "round_id"),
        Index("ix_review_group_assignments_group_id", "group_id"),
        Index("ix_review_group_assignments_active", "active"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    review_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    round_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_review_rounds.id", ondelete="CASCADE"),
        nullable=False,
    )
    group_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.review_groups.id"),
        nullable=False,
    )
    group_code: Mapped[str] = mapped_column(Text, nullable=False)
    group_name: Mapped[str] = mapped_column(Text, nullable=False)
    shift: Mapped[str] = mapped_column(Text, nullable=False)
    function: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    assigned_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    assigned_by: Mapped[str] = mapped_column(Text, nullable=False)
    removed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    review: Mapped[DocumentReview] = relationship(back_populates="group_assignments")
    review_round: Mapped[DocumentReviewRound] = relationship(back_populates="group_assignments")
    employee_assignments: Mapped[list["ReviewEmployeeAssignment"]] = relationship(
        back_populates="group_assignment"
    )


class ReviewEmployeeAssignment(Base):
    """Frozen individual assignment for one review round.

    Status is Pending, Completed, or Excused. One row per round+employee.
    The same person may be assigned again on a later round. Membership churn
    on live groups does not delete or rewrite historical rows.
    """

    __tablename__ = "review_employee_assignments"
    __table_args__ = (
        UniqueConstraint(
            "round_id",
            "employee_id",
            name="uq_review_employee_assignments_round_employee",
        ),
        CheckConstraint(_text("full_name", MAX_EMPLOYEE_FULL_NAME), name="full_name"),
        CheckConstraint(
            _text("employee_number", MAX_EMPLOYEE_NUMBER, optional=True),
            name="employee_number",
        ),
        CheckConstraint(
            _text("employment_organization", MAX_EMPLOYEE_ORGANIZATION, optional=True),
            name="employment_organization",
        ),
        CheckConstraint("btrim(source_system) <> ''", name="source_system"),
        CheckConstraint(
            "shift IS NULL OR " + _in("shift", REVIEW_SHIFTS),
            name="shift",
        ),
        CheckConstraint(
            _text("functional_area", MAX_FUNCTIONAL_AREA, optional=True),
            name="functional_area",
        ),
        CheckConstraint(_in("status", REVIEW_ASSIGNMENT_STATUSES), name="status"),
        CheckConstraint(
            _text("excused_reason", MAX_EXCUSED_REASON, optional=True),
            name="excused_reason",
        ),
        CheckConstraint(
            "(status = 'excused' AND excused_reason IS NOT NULL) "
            "OR (status <> 'excused' AND excused_reason IS NULL)",
            name="status_excused",
        ),
        CheckConstraint(
            "(status = 'completed' AND completed_at IS NOT NULL) "
            "OR (status <> 'completed' AND completed_at IS NULL)",
            name="status_completed",
        ),
        CheckConstraint(
            _in("notification_status", ASSIGNMENT_NOTIFICATION_STATUSES),
            name="notification_status",
        ),
        Index("ix_review_employee_assignments_review_id", "review_id"),
        Index("ix_review_employee_assignments_round_id", "round_id"),
        Index("ix_review_employee_assignments_employee_id", "employee_id"),
        Index("ix_review_employee_assignments_status", "status"),
        Index("ix_review_employee_assignments_group_assignment_id", "group_assignment_id"),
        Index("ix_review_employee_assignments_notification_status", "notification_status"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    review_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    round_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.document_review_rounds.id", ondelete="CASCADE"),
        nullable=False,
    )
    group_assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.review_group_assignments.id"),
    )
    source_group_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.review_groups.id"),
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey(f"{DOCUMENTS_SCHEMA}.review_employees.id"),
        nullable=False,
    )
    employee_public_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    employee_number: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    employment_organization: Mapped[str | None] = mapped_column(Text)
    source_system: Mapped[str] = mapped_column(Text, nullable=False)
    shift: Mapped[str | None] = mapped_column(Text)
    functional_area: Mapped[str | None] = mapped_column(Text)
    group_code: Mapped[str | None] = mapped_column(Text)
    group_name: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    excused_reason: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    status_changed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status_changed_by: Mapped[str] = mapped_column(Text, nullable=False)
    notification_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'not_requested'")
    )
    notified_email: Mapped[str | None] = mapped_column(Text)
    notified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    notification_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    review: Mapped[DocumentReview] = relationship(back_populates="employee_assignments")
    review_round: Mapped[DocumentReviewRound] = relationship(
        back_populates="employee_assignments"
    )
    group_assignment: Mapped[ReviewGroupAssignment | None] = relationship(
        back_populates="employee_assignments"
    )
