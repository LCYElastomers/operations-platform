"""Document Control API schemas."""

import datetime as dt
from typing import Literal

from pydantic import Field

from app.core.schemas import CamelModel
from app.documents.reference import (
    MAX_ARCHIVE_REASON,
    MAX_DEPARTMENT_CODE_LENGTH,
    MAX_DEPARTMENT_DESCRIPTION,
    MAX_DEPARTMENT_NAME,
    MAX_DOCUMENT_NUMBER,
    MAX_DOCUMENT_OWNER,
    MAX_DOCUMENT_REVISION,
    MAX_DOCUMENT_TITLE,
    MAX_SCHEDULE_CHANGE_REASON,
    MAX_SHAREPOINT_URL,
    MAX_SOURCE_ID,
)

ActiveFilter = Literal["all", "active", "inactive"]
DocumentStatusFilter = Literal["all", "draft", "active", "inactive", "archived"]
ReviewComplianceFilter = Literal["all", "current", "due_soon", "overdue", "unscheduled"]


class DepartmentOut(CamelModel):
    id: int
    code: str
    name: str
    description: str | None = None
    active: bool
    display_order: int


class DepartmentListOut(CamelModel):
    departments: list[DepartmentOut]


class DepartmentCreate(CamelModel):
    name: str = Field(min_length=1, max_length=MAX_DEPARTMENT_NAME)
    code: str = Field(min_length=2, max_length=MAX_DEPARTMENT_CODE_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_DEPARTMENT_DESCRIPTION)
    display_order: int = Field(ge=0, default=0)


class DepartmentUpdate(CamelModel):
    name: str = Field(min_length=1, max_length=MAX_DEPARTMENT_NAME)
    description: str | None = Field(default=None, max_length=MAX_DEPARTMENT_DESCRIPTION)
    display_order: int = Field(ge=0)


class DocumentTypeOut(CamelModel):
    code: str
    name: str
    is_default: bool = False


class DocumentTypeListOut(CamelModel):
    document_types: list[DocumentTypeOut]
    default_code: str = Field(description="Default type for document creation.")


class SetupOut(CamelModel):
    """Module readiness without fabricated compliance metrics."""

    schema_ready: bool
    department_count: int
    active_department_count: int
    document_register_ready: bool = False
    reviews_ready: bool = False
    reports_ready: bool = False
    default_document_type: str


class ControlledDocumentOut(CamelModel):
    id: int
    document_number: str
    title: str
    document_type: str
    document_type_label: str
    department_id: int
    department_code: str
    department_name: str
    revision: str
    review_frequency_days: int
    due_next: dt.date | None = None
    last_completed_on: dt.date | None = None
    document_owner: str
    sharepoint_url: str | None = None
    status: str
    status_label: str
    source: str
    source_id: str | None = None
    version: int
    review_compliance: str
    review_compliance_label: str
    archived_at: dt.datetime | None = None
    archive_reason: str | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class ControlledDocumentListOut(CamelModel):
    documents: list[ControlledDocumentOut]


class ControlledDocumentCreate(CamelModel):
    document_number: str = Field(min_length=1, max_length=MAX_DOCUMENT_NUMBER)
    title: str = Field(min_length=1, max_length=MAX_DOCUMENT_TITLE)
    department_id: int = Field(ge=1)
    document_type: str = Field(min_length=1, max_length=50)
    revision: str = Field(min_length=1, max_length=MAX_DOCUMENT_REVISION)
    review_frequency_days: int = Field(ge=1, default=365)
    due_next: dt.date | None = None
    last_completed_on: dt.date | None = None
    document_owner: str = Field(min_length=1, max_length=MAX_DOCUMENT_OWNER)
    sharepoint_url: str | None = Field(default=None, max_length=MAX_SHAREPOINT_URL)
    status: str = Field(default="active", max_length=20)
    source: str = Field(default="manual", max_length=20)
    source_id: str | None = Field(default=None, max_length=MAX_SOURCE_ID)


class ControlledDocumentUpdate(CamelModel):
    version: int = Field(ge=1)
    document_number: str = Field(min_length=1, max_length=MAX_DOCUMENT_NUMBER)
    title: str = Field(min_length=1, max_length=MAX_DOCUMENT_TITLE)
    department_id: int = Field(ge=1)
    document_type: str = Field(min_length=1, max_length=50)
    revision: str = Field(min_length=1, max_length=MAX_DOCUMENT_REVISION)
    review_frequency_days: int = Field(ge=1)
    due_next: dt.date | None = None
    last_completed_on: dt.date | None = None
    document_owner: str = Field(min_length=1, max_length=MAX_DOCUMENT_OWNER)
    sharepoint_url: str | None = Field(default=None, max_length=MAX_SHAREPOINT_URL)
    status: str = Field(min_length=1, max_length=20)
    schedule_change_reason: str | None = Field(
        default=None, max_length=MAX_SCHEDULE_CHANGE_REASON
    )


class ControlledDocumentArchive(CamelModel):
    version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=MAX_ARCHIVE_REASON)


class ControlledDocumentRestore(CamelModel):
    version: int = Field(ge=1)
