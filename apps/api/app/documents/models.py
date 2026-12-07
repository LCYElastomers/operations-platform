"""Document Control ORM models.

DOCCTRL-010 created the department catalog. DOCCTRL-020 adds optional
description for administration. DOCCTRL-030 adds the controlled-document
register. Review cycles arrive in later packages.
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
    DEPARTMENT_CODE_PATTERN,
    DOCUMENT_SOURCES,
    DOCUMENT_STATUSES,
    DOCUMENT_TYPES,
    MAX_ARCHIVE_REASON,
    MAX_DEPARTMENT_DESCRIPTION,
    MAX_DOCUMENT_NUMBER,
    MAX_DOCUMENT_OWNER,
    MAX_DOCUMENT_REVISION,
    MAX_DOCUMENT_TITLE,
    MAX_SHAREPOINT_URL,
    MAX_SOURCE_ID,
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


class ControlledDocument(Base):
    """Master register row for a controlled document.

    Document numbers are preserved as entered (trimmed). Uniqueness is enforced
    per department + document type on the normalized key. Review compliance is
    derived on read from ``due_next`` and is never stored. Soft-archive via
    ``status='archived'`` plus archive columns; never hard-delete.
    """

    __tablename__ = "controlled_documents"
    __table_args__ = (
        UniqueConstraint(
            "department_id",
            "document_type",
            "document_number_key",
            name="uq_controlled_documents_dept_type_number",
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
    revision: Mapped[str] = mapped_column(Text, nullable=False)
    review_frequency_days: Mapped[int] = mapped_column(Integer, nullable=False)
    due_next: Mapped[dt.date | None] = mapped_column(Date)
    last_completed_on: Mapped[dt.date | None] = mapped_column(Date)
    document_owner: Mapped[str] = mapped_column(Text, nullable=False)
    sharepoint_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'manual'"))
    source_id: Mapped[str | None] = mapped_column(Text)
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
