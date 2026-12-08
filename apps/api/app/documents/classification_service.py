"""Document classification catalog administration."""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.recorder import AuditChange, record_changes
from app.documents.models import DocumentClassification
from app.documents.reference import (
    CLASSIFICATION_CODE_PATTERN,
    MAX_CLASSIFICATION_DESCRIPTION,
    MAX_CLASSIFICATION_NAME,
)
from app.documents.schemas import (
    ActiveFilter,
    ClassificationCreate,
    ClassificationListOut,
    ClassificationOut,
    ClassificationUpdate,
)
from app.documents.service import Actor

ENTITY_TYPE = "documents.document_classification"
_CODE_RE = re.compile(CLASSIFICATION_CODE_PATTERN)


class ClassificationRuleError(ValueError):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


class ClassificationNotFoundError(LookupError):
    pass


def _entity_key(classification_id: int) -> str:
    return f"document-classifications/{classification_id}"


def _snapshot(row: DocumentClassification) -> dict[str, Any]:
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "description": row.description,
        "active": row.active,
        "display_order": row.display_order,
    }


def _out(row: DocumentClassification) -> ClassificationOut:
    return ClassificationOut(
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
        raise ClassificationRuleError(
            "name_required", "Enter a classification name.", field="name"
        )
    if len(name) > MAX_CLASSIFICATION_NAME:
        raise ClassificationRuleError(
            "name_too_long",
            f"Keep the name under {MAX_CLASSIFICATION_NAME} characters.",
            field="name",
        )
    return name


def _normalize_description(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > MAX_CLASSIFICATION_DESCRIPTION:
        raise ClassificationRuleError(
            "description_too_long",
            f"Keep the description under {MAX_CLASSIFICATION_DESCRIPTION} characters.",
            field="description",
        )
    return text


def normalize_classification_code(value: str) -> str:
    code = value.strip().upper()
    if not code:
        raise ClassificationRuleError(
            "code_required", "Enter a classification code.", field="code"
        )
    if not _CODE_RE.fullmatch(code):
        raise ClassificationRuleError(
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
    row: DocumentClassification,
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


def list_classifications(
    db: Session,
    *,
    include_inactive: bool = False,
    active: ActiveFilter | None = None,
    q: str | None = None,
) -> ClassificationListOut:
    statement = select(DocumentClassification).order_by(
        DocumentClassification.display_order,
        DocumentClassification.code,
        DocumentClassification.id,
    )
    if active == "active":
        statement = statement.where(DocumentClassification.active.is_(True))
    elif active == "inactive":
        statement = statement.where(DocumentClassification.active.is_(False))
    elif active == "all":
        pass
    elif not include_inactive:
        statement = statement.where(DocumentClassification.active.is_(True))
    text = q.strip() if q else ""
    if text:
        pattern = f"%{text}%"
        statement = statement.where(
            or_(
                DocumentClassification.name.ilike(pattern),
                DocumentClassification.code.ilike(pattern),
                DocumentClassification.description.ilike(pattern),
            )
        )
    rows = list(db.scalars(statement))
    return ClassificationListOut(classifications=[_out(row) for row in rows])


def list_classification_reference(db: Session) -> ClassificationListOut:
    return list_classifications(db, include_inactive=False, active="active")


def create_classification(
    db: Session, request: ClassificationCreate, actor: Actor
) -> ClassificationOut:
    code = normalize_classification_code(request.code)
    name = _normalize_name(request.name)
    description = _normalize_description(request.description)
    row = DocumentClassification(
        code=code,
        name=name,
        description=description,
        active=True,
        display_order=request.display_order,
        created_at=actor.now,
        created_by=actor.actor_id,
        updated_at=actor.now,
        updated_by=actor.actor_id,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as error:
        raise ClassificationRuleError(
            "code_taken",
            "That classification code is already in use.",
            field="code",
        ) from error
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="create",
        row=row,
        old_value=None,
        new_value=_snapshot(row),
    )
    return _out(row)


def update_classification(
    db: Session, classification_id: int, request: ClassificationUpdate, actor: Actor
) -> ClassificationOut:
    row = db.get(DocumentClassification, classification_id, with_for_update=True)
    if row is None:
        raise ClassificationNotFoundError(classification_id)
    old = _snapshot(row)
    row.name = _normalize_name(request.name)
    row.description = _normalize_description(request.description)
    row.display_order = request.display_order
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    db.flush()
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        row=row,
        old_value=old,
        new_value=_snapshot(row),
    )
    return _out(row)


def _set_active(
    db: Session, classification_id: int, actor: Actor, *, active: bool
) -> ClassificationOut:
    row = db.get(DocumentClassification, classification_id, with_for_update=True)
    if row is None:
        raise ClassificationNotFoundError(classification_id)
    if row.active is active:
        return _out(row)
    old = _snapshot(row)
    row.active = active
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    db.flush()
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        row=row,
        old_value=old,
        new_value=_snapshot(row),
    )
    return _out(row)


def deactivate_classification(
    db: Session, classification_id: int, actor: Actor
) -> ClassificationOut:
    return _set_active(db, classification_id, actor, active=False)


def reactivate_classification(
    db: Session, classification_id: int, actor: Actor
) -> ClassificationOut:
    return _set_active(db, classification_id, actor, active=True)


def classification_count(db: Session) -> tuple[int, int]:
    total = db.scalar(select(func.count()).select_from(DocumentClassification)) or 0
    active = (
        db.scalar(
            select(func.count())
            .select_from(DocumentClassification)
            .where(DocumentClassification.active.is_(True))
        )
        or 0
    )
    return int(total), int(active)
