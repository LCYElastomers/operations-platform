"""Document Control ORM models.

DOCCTRL-010 created the department catalog. DOCCTRL-020 adds optional
description for administration. DOCCTRL-030 adds the controlled-document
register. DOCCTRL-040 adds review cycles and required-change actions.
"""

import datetime as dt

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
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.documents.reference import (
    CLASSIFICATION_CODE_PATTERN,
    DEPARTMENT_CODE_PATTERN,
    DOCUMENT_SOURCES,
    DOCUMENT_STATUSES,
    DOCUMENT_TYPES,
    MAX_ARCHIVE_REASON,
    MAX_CLASSIFICATION_DESCRIPTION,
    MAX_DEPARTMENT_DESCRIPTION,
    MAX_DOCUMENT_NUMBER,
    MAX_DOCUMENT_OWNER,
    MAX_DOCUMENT_REVISION,
    MAX_DOCUMENT_TITLE,
    MAX_RESOLUTION_NOTES,
    MAX_REVIEW_ACTION_TEXT,
    MAX_REVIEW_NOTES,
    MAX_SHAREPOINT_URL,
    MAX_SOURCE_ID,
    REVIEW_ACTION_STATUSES,
    REVIEW_FREQUENCY_UNITS,
    REVIEW_OUTCOMES,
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
        CheckConstraint(_text("revision", MAX_DOCUMENT_REVISION), name="revision"),
        CheckConstraint("review_frequency_days >= 1", name="review_frequency_days"),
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
        CheckConstraint(_in("status", DOCUMENT_STATUSES), name="status"),
        CheckConstraint(_in("source", DOCUMENT_SOURCES), name="source"),
        CheckConstraint(_text("source_id", MAX_SOURCE_ID, optional=True), name="source_id"),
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
    revision: Mapped[str] = mapped_column(Text, nullable=False)
    revision_effective_date: Mapped[dt.date | None] = mapped_column(Date)
    review_frequency_days: Mapped[int] = mapped_column(Integer, nullable=False)
    review_frequency_unit: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'days'")
    )
    due_next: Mapped[dt.date | None] = mapped_column(Date)
    last_completed_on: Mapped[dt.date | None] = mapped_column(Date)
    document_owner: Mapped[str] = mapped_column(Text, nullable=False)
    sharepoint_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'manual'"))
    source_id: Mapped[str | None] = mapped_column(Text)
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
        CheckConstraint("frequency_days_snapshot >= 1", name="frequency_days_snapshot"),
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
    frequency_days_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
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
