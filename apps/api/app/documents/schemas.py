"""Document Control API schemas (DOCCTRL-010 foundations)."""

from pydantic import Field

from app.core.schemas import CamelModel


class DepartmentOut(CamelModel):
    id: int
    code: str
    name: str
    active: bool
    display_order: int


class DepartmentListOut(CamelModel):
    departments: list[DepartmentOut]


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
