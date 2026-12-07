"""Document Control endpoints (``/documents``).

DOCCTRL-010: foundation reads. DOCCTRL-020: department administration.
"""

import datetime as dt
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.authorization import UserPrincipal, require_permission
from app.core.permissions import Permission
from app.db.session import DatabaseNotConfiguredError, get_sessionmaker
from app.documents import service
from app.documents.schemas import (
    ActiveFilter,
    DepartmentCreate,
    DepartmentListOut,
    DepartmentOut,
    DepartmentUpdate,
    DocumentTypeListOut,
    SetupOut,
)

router = APIRouter(prefix="/documents", tags=["documents"])

Viewer = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_VIEW))]
Admin = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_ADMIN))]


def _database_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "error": "database_unavailable",
            "message": "Document Control is unavailable because the database could not be reached.",
        },
    )


def _error(status_code: int, error: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"error": error, "message": message, **extra}
    )


def _write_error(error: Exception) -> HTTPException:
    if isinstance(error, service.DepartmentNotFoundError):
        return _error(status.HTTP_404_NOT_FOUND, "department_not_found", "No such department.")
    if isinstance(error, service.DepartmentRuleError):
        return _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            error.error,
            error.message,
            field=error.field,
        )
    return _database_unavailable()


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


def _actor(principal: UserPrincipal) -> service.Actor:
    return service.Actor(principal.actor_id, dt.datetime.now(dt.UTC))


@router.get("/setup", response_model=SetupOut)
def get_setup(_viewer: Viewer, db: Db) -> SetupOut:
    return service.setup_status(db)


@router.get("/document-types", response_model=DocumentTypeListOut)
def get_document_types(_viewer: Viewer) -> DocumentTypeListOut:
    return service.list_document_types()


@router.get("/departments/reference", response_model=DepartmentListOut)
def get_department_reference(_viewer: Viewer, db: Db) -> DepartmentListOut:
    """Active departments for future document forms (read-only)."""
    return service.list_department_reference(db)


@router.get("/departments", response_model=DepartmentListOut)
def list_departments(
    viewer: Viewer,
    db: Db,
    include_inactive: Annotated[bool, Query()] = False,
    active: Annotated[ActiveFilter | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> DepartmentListOut:
    """Department catalog.

    Active-only by default for forms. Administration may pass ``include_inactive``,
    ``active``, and ``q``; listing inactive departments requires admin.
    """
    wants_inactive = include_inactive or active in {"all", "inactive"}
    if wants_inactive and not viewer.has(Permission.DOCUMENT_CONTROL_ADMIN):
        raise _error(
            status.HTTP_403_FORBIDDEN,
            "permission_denied",
            "Listing inactive departments requires Document Control administration.",
        )
    return service.list_departments(
        db, include_inactive=include_inactive, active=active, q=q
    )


def _commit(db: Session, result: DepartmentOut) -> DepartmentOut:
    db.commit()
    return result


@router.post(
    "/departments",
    response_model=DepartmentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_department(admin: Admin, db: Db, body: DepartmentCreate) -> DepartmentOut:
    try:
        return _commit(db, service.create_department(db, body, _actor(admin)))
    except (service.DepartmentRuleError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.patch("/departments/{department_id}", response_model=DepartmentOut)
def update_department(
    admin: Admin, db: Db, department_id: int, body: DepartmentUpdate
) -> DepartmentOut:
    try:
        return _commit(db, service.update_department(db, department_id, body, _actor(admin)))
    except (
        service.DepartmentNotFoundError,
        service.DepartmentRuleError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/departments/{department_id}/deactivate", response_model=DepartmentOut)
def deactivate_department(admin: Admin, db: Db, department_id: int) -> DepartmentOut:
    try:
        return _commit(db, service.deactivate_department(db, department_id, _actor(admin)))
    except (service.DepartmentNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/departments/{department_id}/reactivate", response_model=DepartmentOut)
def reactivate_department(admin: Admin, db: Db, department_id: int) -> DepartmentOut:
    try:
        return _commit(db, service.reactivate_department(db, department_id, _actor(admin)))
    except (service.DepartmentNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error
