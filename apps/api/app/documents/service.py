"""Document Control services: department catalog and module foundation."""

from __future__ import annotations

import datetime as dt
import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.recorder import AuditChange, record_changes
from app.documents.models import Department
from app.documents.reference import (
    DEFAULT_DOCUMENT_TYPE,
    DEPARTMENT_CODE_PATTERN,
    DOCUMENT_TYPES,
    MAX_DEPARTMENT_DESCRIPTION,
    MAX_DEPARTMENT_NAME,
)
from app.documents.schemas import (
    ActiveFilter,
    DepartmentCreate,
    DepartmentListOut,
    DepartmentOut,
    DepartmentUpdate,
    DocumentTypeListOut,
    DocumentTypeOut,
    SetupOut,
)

ENTITY_TYPE = "documents.department"
_CODE_RE = re.compile(DEPARTMENT_CODE_PATTERN)


@dataclass(frozen=True)
class Actor:
    actor_id: str
    now: dt.datetime


class DepartmentRuleError(ValueError):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


class DepartmentNotFoundError(LookupError):
    pass


def _entity_key(department_id: int) -> str:
    return f"departments/{department_id}"


def _snapshot(row: Department) -> dict[str, Any]:
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "description": row.description,
        "active": row.active,
        "display_order": row.display_order,
    }


def _out(row: Department) -> DepartmentOut:
    return DepartmentOut(
        id=row.id,
        code=row.code,
        name=row.name,
        description=row.description,
        active=row.active,
        display_order=row.display_order,
    )


def _normalize_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise DepartmentRuleError("name_required", "Enter a department name.", field="name")
    if len(name) > MAX_DEPARTMENT_NAME:
        raise DepartmentRuleError(
            "name_too_long",
            f"Keep the name under {MAX_DEPARTMENT_NAME} characters.",
            field="name",
        )
    return name


def _normalize_description(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > MAX_DEPARTMENT_DESCRIPTION:
        raise DepartmentRuleError(
            "description_too_long",
            f"Keep the description under {MAX_DEPARTMENT_DESCRIPTION} characters.",
            field="description",
        )
    return text


def normalize_department_code(value: str) -> str:
    """Uppercase and validate a department code for create."""
    code = value.strip().upper()
    if not code:
        raise DepartmentRuleError("code_required", "Enter a department code.", field="code")
    if not _CODE_RE.fullmatch(code):
        raise DepartmentRuleError(
            "code_invalid",
            "Use 2–16 characters: start with a letter, then letters or digits only.",
            field="code",
        )
    return code


def _audit(
    db: Session,
    *,
    actor: Actor,
    change_set_id: uuid.UUID,
    action: str,
    row: Department,
    old_value: dict[str, Any] | None,
    new_value: dict[str, Any] | None,
) -> None:
    record_changes(
        db,
        actor_id=actor.actor_id,
        change_set_id=change_set_id,
        occurred_at=actor.now,
        changes=[
            AuditChange(
                action=action,  # type: ignore[arg-type]
                entity_type=ENTITY_TYPE,
                entity_key=_entity_key(row.id),
                old_value=old_value,
                new_value=new_value,
            )
        ],
    )


def list_departments(
    db: Session,
    *,
    include_inactive: bool = False,
    active: ActiveFilter | None = None,
    q: str | None = None,
) -> DepartmentListOut:
    statement = select(Department).order_by(
        Department.display_order, Department.code, Department.id
    )
    if active == "active":
        statement = statement.where(Department.active.is_(True))
    elif active == "inactive":
        statement = statement.where(Department.active.is_(False))
    elif active == "all":
        pass
    elif not include_inactive:
        statement = statement.where(Department.active.is_(True))
    text = q.strip() if q else ""
    if text:
        pattern = f"%{text}%"
        statement = statement.where(
            or_(
                Department.name.ilike(pattern),
                Department.code.ilike(pattern),
                Department.description.ilike(pattern),
            )
        )
    rows = list(db.scalars(statement))
    return DepartmentListOut(departments=[_out(row) for row in rows])


def list_department_reference(db: Session) -> DepartmentListOut:
    """Active departments only — for future document forms."""
    return list_departments(db, include_inactive=False, active="active")


def create_department(db: Session, request: DepartmentCreate, actor: Actor) -> DepartmentOut:
    name = _normalize_name(request.name)
    code = normalize_department_code(request.code)
    description = _normalize_description(request.description)
    display_order = request.display_order

    existing = db.scalar(select(Department.id).where(Department.code == code))
    if existing is not None:
        raise DepartmentRuleError(
            "code_duplicate",
            f"Department code {code} already exists.",
            field="code",
        )

    row = Department(
        code=code,
        name=name,
        description=description,
        active=True,
        display_order=display_order,
        created_at=actor.now,
        created_by=actor.actor_id,
        updated_at=actor.now,
        updated_by=actor.actor_id,
    )
    db.add(row)
    change_set = uuid.uuid4()
    try:
        db.flush()
    except IntegrityError as error:
        raise DepartmentRuleError(
            "code_duplicate",
            f"Department code {code} already exists.",
            field="code",
        ) from error
    _audit(
        db,
        actor=actor,
        change_set_id=change_set,
        action="create",
        row=row,
        old_value=None,
        new_value=_snapshot(row),
    )
    db.flush()
    return _out(row)


def update_department(
    db: Session, department_id: int, request: DepartmentUpdate, actor: Actor
) -> DepartmentOut:
    row = db.get(Department, department_id, with_for_update=True)
    if row is None:
        raise DepartmentNotFoundError(department_id)

    name = _normalize_name(request.name)
    description = _normalize_description(request.description)
    old = _snapshot(row)
    row.name = name
    row.description = description
    row.display_order = request.display_order
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    new = _snapshot(row)
    if old == new:
        return _out(row)

    change_set = uuid.uuid4()
    _audit(
        db,
        actor=actor,
        change_set_id=change_set,
        action="update",
        row=row,
        old_value=old,
        new_value=new,
    )
    db.flush()
    return _out(row)


def deactivate_department(db: Session, department_id: int, actor: Actor) -> DepartmentOut:
    return _set_active(db, department_id, actor, active=False)


def reactivate_department(db: Session, department_id: int, actor: Actor) -> DepartmentOut:
    return _set_active(db, department_id, actor, active=True)


def _set_active(
    db: Session, department_id: int, actor: Actor, *, active: bool
) -> DepartmentOut:
    row = db.get(Department, department_id, with_for_update=True)
    if row is None:
        raise DepartmentNotFoundError(department_id)
    if row.active is active:
        return _out(row)

    old = _snapshot(row)
    row.active = active
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    new = _snapshot(row)
    change_set = uuid.uuid4()
    _audit(
        db,
        actor=actor,
        change_set_id=change_set,
        action="update",
        row=row,
        old_value=old,
        new_value=new,
    )
    db.flush()
    return _out(row)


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
