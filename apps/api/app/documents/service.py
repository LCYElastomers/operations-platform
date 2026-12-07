"""Document Control read services for the DOCCTRL-010 foundation."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.documents.models import Department
from app.documents.reference import DEFAULT_DOCUMENT_TYPE, DOCUMENT_TYPES
from app.documents.schemas import (
    DepartmentListOut,
    DepartmentOut,
    DocumentTypeListOut,
    DocumentTypeOut,
    SetupOut,
)


def list_departments(db: Session, *, include_inactive: bool = False) -> DepartmentListOut:
    statement = select(Department).order_by(Department.display_order, Department.code)
    if not include_inactive:
        statement = statement.where(Department.active.is_(True))
    rows = list(db.scalars(statement))
    return DepartmentListOut(
        departments=[
            DepartmentOut(
                id=row.id,
                code=row.code,
                name=row.name,
                active=row.active,
                display_order=row.display_order,
            )
            for row in rows
        ]
    )


def list_document_types() -> DocumentTypeListOut:
    return DocumentTypeListOut(
        document_types=[
            DocumentTypeOut(code=code, name=name, is_default=code == DEFAULT_DOCUMENT_TYPE)
            for code, name in DOCUMENT_TYPES.items()
        ],
        default_code=DEFAULT_DOCUMENT_TYPE,
    )


def setup_status(db: Session) -> SetupOut:
    total = db.scalar(select(func.count()).select_from(Department)) or 0
    active = (
        db.scalar(select(func.count()).select_from(Department).where(Department.active.is_(True)))
        or 0
    )
    return SetupOut(
        schema_ready=True,
        department_count=total,
        active_department_count=active,
        document_register_ready=False,
        reviews_ready=False,
        reports_ready=False,
        default_document_type=DEFAULT_DOCUMENT_TYPE,
    )
