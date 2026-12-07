"""Document Control API schemas."""

from typing import Literal

from pydantic import Field

from app.core.schemas import CamelModel
from app.documents.reference import (
    MAX_DEPARTMENT_CODE_LENGTH,
    MAX_DEPARTMENT_DESCRIPTION,
    MAX_DEPARTMENT_NAME,
)

ActiveFilter = Literal["all", "active", "inactive"]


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
    default_code: str = Field(description="Default type for future document creation.")


class SetupOut(CamelModel):
    """Module readiness without fabricated compliance metrics."""

    schema_ready: bool
    department_count: int
    active_department_count: int
    document_register_ready: bool = False
    reviews_ready: bool = False
    reports_ready: bool = False
    default_document_type: str
