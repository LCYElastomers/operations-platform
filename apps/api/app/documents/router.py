"""Document Control endpoints (``/documents``).

DOCCTRL-010 exposes read-only foundation data: departments, document types and
module setup status. Mutating document and review APIs arrive later.
"""

from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.authorization import UserPrincipal, require_permission
from app.core.permissions import Permission
from app.db.session import DatabaseNotConfiguredError, get_sessionmaker
from app.documents import service
from app.documents.schemas import DepartmentListOut, DocumentTypeListOut, SetupOut

router = APIRouter(prefix="/documents", tags=["documents"])

Viewer = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_VIEW))]


def _database_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "error": "database_unavailable",
            "message": "Document Control is unavailable because the database could not be reached.",
        },
    )


def get_db() -> Iterator[Session]:
    try:
        sessionmaker = get_sessionmaker()
    except DatabaseNotConfiguredError:
        raise _database_unavailable() from None
    db = sessionmaker()
    try:
        yield db
    finally:
        db.close()


Db = Annotated[Session, Depends(get_db)]


@router.get("/setup", response_model=SetupOut)
def get_setup(_viewer: Viewer, db: Db) -> SetupOut:
    return service.setup_status(db)


@router.get("/departments", response_model=DepartmentListOut)
def get_departments(
    _viewer: Viewer,
    db: Db,
    include_inactive: bool = Query(False),
) -> DepartmentListOut:
    return service.list_departments(db, include_inactive=include_inactive)


@router.get("/document-types", response_model=DocumentTypeListOut)
def get_document_types(_viewer: Viewer) -> DocumentTypeListOut:
    return service.list_document_types()
