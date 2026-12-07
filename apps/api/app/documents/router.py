"""Document Control endpoints (``/documents``).

DOCCTRL-010: foundation reads. DOCCTRL-020: department administration.
DOCCTRL-030: controlled-document register.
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
from app.documents import register_service, service
from app.documents.schemas import (
    ActiveFilter,
    ControlledDocumentArchive,
    ControlledDocumentCreate,
    ControlledDocumentListOut,
    ControlledDocumentOut,
    ControlledDocumentRestore,
    ControlledDocumentUpdate,
    DepartmentCreate,
    DepartmentListOut,
    DepartmentOut,
    DepartmentUpdate,
    DocumentStatusFilter,
    DocumentTypeListOut,
    ReviewComplianceFilter,
    SetupOut,
)

router = APIRouter(prefix="/documents", tags=["documents"])

Viewer = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_VIEW))]
Creator = Annotated[
    UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_CREATE))
]
Editor = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_EDIT))]
Archiver = Annotated[
    UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_ARCHIVE))
]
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
    if isinstance(error, register_service.DocumentNotFoundError):
        return _error(status.HTTP_404_NOT_FOUND, "document_not_found", "No such document.")
    if isinstance(error, register_service.DocumentConflictError):
        return _error(
            status.HTTP_409_CONFLICT,
            "edit_conflict",
            "The document changed since it was loaded; nothing was saved.",
            current=error.current.model_dump(by_alias=True, mode="json"),
        )
    if isinstance(error, (service.DepartmentRuleError, register_service.DocumentRuleError)):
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


def _commit[T](db: Session, result: T) -> T:
    db.commit()
    return result


@router.get("/setup", response_model=SetupOut)
def get_setup(_viewer: Viewer, db: Db) -> SetupOut:
    return service.setup_status(db)


@router.get("/document-types", response_model=DocumentTypeListOut)
def get_document_types(_viewer: Viewer) -> DocumentTypeListOut:
    return service.list_document_types()


@router.get("/departments/reference", response_model=DepartmentListOut)
def get_department_reference(_viewer: Viewer, db: Db) -> DepartmentListOut:
    """Active departments for document forms (read-only)."""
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


@router.get("/controlled-documents", response_model=ControlledDocumentListOut)
def list_controlled_documents(
    _viewer: Viewer,
    db: Db,
    q: Annotated[str | None, Query(max_length=200)] = None,
    department_id: Annotated[int | None, Query(ge=1)] = None,
    document_type: Annotated[str | None, Query(max_length=50)] = None,
    review_status: Annotated[ReviewComplianceFilter, Query()] = "all",
    status_filter: Annotated[DocumentStatusFilter, Query(alias="status")] = "active",
) -> ControlledDocumentListOut:
    return register_service.list_controlled_documents(
        db,
        q=q,
        department_id=department_id,
        document_type=document_type,
        review_compliance_filter=review_status,
        status=status_filter,
    )


@router.get("/controlled-documents/{document_id}", response_model=ControlledDocumentOut)
def get_controlled_document(
    _viewer: Viewer, db: Db, document_id: int
) -> ControlledDocumentOut:
    try:
        return register_service.get_controlled_document(db, document_id)
    except register_service.DocumentNotFoundError as error:
        raise _write_error(error) from error


@router.post(
    "/controlled-documents",
    response_model=ControlledDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_controlled_document(
    creator: Creator, db: Db, body: ControlledDocumentCreate
) -> ControlledDocumentOut:
    try:
        return _commit(
            db, register_service.create_controlled_document(db, body, _actor(creator))
        )
    except (register_service.DocumentRuleError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.patch(
    "/controlled-documents/{document_id}",
    response_model=ControlledDocumentOut,
)
def update_controlled_document(
    editor: Editor, db: Db, document_id: int, body: ControlledDocumentUpdate
) -> ControlledDocumentOut:
    try:
        return _commit(
            db,
            register_service.update_controlled_document(
                db, document_id, body, _actor(editor)
            ),
        )
    except (
        register_service.DocumentNotFoundError,
        register_service.DocumentRuleError,
        register_service.DocumentConflictError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/controlled-documents/{document_id}/archive",
    response_model=ControlledDocumentOut,
)
def archive_controlled_document(
    archiver: Archiver, db: Db, document_id: int, body: ControlledDocumentArchive
) -> ControlledDocumentOut:
    try:
        return _commit(
            db,
            register_service.archive_controlled_document(
                db, document_id, body, _actor(archiver)
            ),
        )
    except (
        register_service.DocumentNotFoundError,
        register_service.DocumentRuleError,
        register_service.DocumentConflictError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/controlled-documents/{document_id}/restore",
    response_model=ControlledDocumentOut,
)
def restore_controlled_document(
    archiver: Archiver, db: Db, document_id: int, body: ControlledDocumentRestore
) -> ControlledDocumentOut:
    try:
        return _commit(
            db,
            register_service.restore_controlled_document(
                db, document_id, body, _actor(archiver)
            ),
        )
    except (
        register_service.DocumentNotFoundError,
        register_service.DocumentRuleError,
        register_service.DocumentConflictError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error
