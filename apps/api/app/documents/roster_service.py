"""Document Control review roster and assignment groups (DOCCTRL-085).

Employees are independent of application user accounts. Groups are shift ×
function assignment pools for future review expansion (DOCCTRL-086). Soft
deactivate only; membership history is preserved via left_at / rejoin.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.audit.recorder import AuditChange, record_changes
from app.documents.email_generation import (
    notification_email_eligible,
    propose_lcy_email,
)
from app.documents.email_util import normalize_email
from app.documents.models import ReviewEmployee, ReviewGroup, ReviewGroupMember
from app.documents.name_util import compose_full_name, title_case_name_part
from app.documents.reference import (
    EMPLOYEE_EMAIL_ORIGINS,
    EMPLOYEE_NAME_ORIGINS,
    EMPLOYEE_NAME_PARSE_STATUSES,
    EMPLOYEE_SOURCE_SYSTEMS,
    MAX_EMPLOYEE_FIRST_NAME,
    MAX_EMPLOYEE_FULL_NAME,
    MAX_EMPLOYEE_LAST_NAME,
    MAX_EMPLOYEE_NUMBER,
    MAX_EMPLOYEE_ORGANIZATION,
    MAX_EXTERNAL_SOURCE_ID,
    MAX_FUNCTIONAL_AREA,
    MAX_REVIEW_GROUP_DESCRIPTION,
    MAX_REVIEW_GROUP_NAME,
    REVIEW_GROUP_CODE_PATTERN,
    REVIEW_GROUP_FUNCTIONS,
    REVIEW_SHIFTS,
)
from app.documents.schemas import (
    ActiveFilter,
    GenerateMissingEmailApplyResultOut,
    GenerateMissingEmailsApplyIn,
    GenerateMissingEmailsApplyOut,
    GenerateMissingEmailsPreviewOut,
    GenerateMissingEmailsPreviewRowOut,
    ReviewEmployeeCreate,
    ReviewEmployeeListOut,
    ReviewEmployeeOut,
    ReviewEmployeeUpdate,
    ReviewGroupCreate,
    ReviewGroupDetailOut,
    ReviewGroupListOut,
    ReviewGroupMemberAdd,
    ReviewGroupMemberOut,
    ReviewGroupOut,
    ReviewGroupUpdate,
)
from app.documents.service import Actor

EMPLOYEE_ENTITY = "documents.review_employee"
GROUP_ENTITY = "documents.review_group"
MEMBER_ENTITY = "documents.review_group_member"

_GROUP_CODE_RE = re.compile(REVIEW_GROUP_CODE_PATTERN)


class RosterRuleError(ValueError):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


class EmployeeNotFoundError(LookupError):
    pass


class GroupNotFoundError(LookupError):
    pass


class MemberNotFoundError(LookupError):
    pass


def _employee_key(employee_pk: int) -> str:
    return f"review-employees/{employee_pk}"


def _group_key(group_id: int) -> str:
    return f"review-groups/{group_id}"


def _member_key(member_id: int) -> str:
    return f"review-group-members/{member_id}"


def _opt_text(
    value: str | None,
    *,
    field: str,
    max_length: int,
    too_long: str,
) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > max_length:
        raise RosterRuleError(too_long, f"Keep under {max_length} characters.", field=field)
    return text


def _required_name_part(value: str, *, field: str, max_length: int) -> str:
    name = title_case_name_part(value)
    if not name:
        label = "first name" if field == "firstName" else "last name"
        raise RosterRuleError("name_required", f"Enter a {label}.", field=field)
    if len(name) > max_length:
        raise RosterRuleError(
            "name_too_long",
            f"Keep under {max_length} characters.",
            field=field,
        )
    return name


def _names_from_request(*, first_name: str, last_name: str) -> tuple[str, str, str]:
    first = _required_name_part(
        first_name, field="firstName", max_length=MAX_EMPLOYEE_FIRST_NAME
    )
    last = _required_name_part(last_name, field="lastName", max_length=MAX_EMPLOYEE_LAST_NAME)
    full = compose_full_name(first, last)
    if len(full) > MAX_EMPLOYEE_FULL_NAME:
        raise RosterRuleError(
            "name_too_long",
            f"Keep the full name under {MAX_EMPLOYEE_FULL_NAME} characters.",
            field="fullName",
        )
    return first, last, full


def _normalize_source(value: str) -> str:
    code = value.strip().upper()
    if code not in EMPLOYEE_SOURCE_SYSTEMS:
        raise RosterRuleError(
            "source_system_invalid",
            "Choose OperatorHub, Mundy MOM, or Manual.",
            field="sourceSystem",
        )
    return code


def _normalize_shift(value: str | None) -> str | None:
    if value is None:
        return None
    code = value.strip().upper()
    if not code:
        return None
    if code not in REVIEW_SHIFTS:
        raise RosterRuleError(
            "shift_invalid",
            "Shift must be A, B, C, or D.",
            field="shift",
        )
    return code


def _normalize_function(value: str) -> str:
    code = value.strip().upper()
    if code not in REVIEW_GROUP_FUNCTIONS:
        raise RosterRuleError(
            "function_invalid",
            "Function must be Finishing, Reaction, or Supervisor.",
            field="function",
        )
    return code


def _normalize_group_code(value: str) -> str:
    code = value.strip().upper()
    if not code:
        raise RosterRuleError("code_required", "Enter a group code.", field="code")
    if not _GROUP_CODE_RE.fullmatch(code):
        raise RosterRuleError(
            "code_invalid",
            "Use 2–32 characters: start with a letter, then letters, digits, or underscores.",
            field="code",
        )
    return code


def _normalize_group_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise RosterRuleError("name_required", "Enter a group name.", field="name")
    if len(name) > MAX_REVIEW_GROUP_NAME:
        raise RosterRuleError(
            "name_too_long",
            f"Keep the name under {MAX_REVIEW_GROUP_NAME} characters.",
            field="name",
        )
    return name


def _employee_snapshot(row: ReviewEmployee) -> dict[str, Any]:
    return {
        "id": row.id,
        "employee_id": str(row.employee_id),
        "employee_number": row.employee_number,
        "full_name": row.full_name,
        "first_name": row.first_name,
        "last_name": row.last_name,
        "original_imported_name": row.original_imported_name,
        "name_origin": row.name_origin,
        "name_parse_status": row.name_parse_status,
        "employment_organization": row.employment_organization,
        "source_system": row.source_system,
        "external_source_id": row.external_source_id,
        "active": row.active,
        "shift": row.shift,
        "functional_area": row.functional_area,
        "email": row.email,
        "email_origin": row.email_origin,
        "email_verified": row.email_verified,
    }


def _group_snapshot(row: ReviewGroup) -> dict[str, Any]:
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "shift": row.shift,
        "function": row.function,
        "active": row.active,
        "description": row.description,
        "display_order": row.display_order,
    }


def _member_snapshot(row: ReviewGroupMember) -> dict[str, Any]:
    return {
        "id": row.id,
        "group_id": row.group_id,
        "employee_id": row.employee_id,
        "active": row.active,
        "joined_at": row.joined_at.isoformat() if row.joined_at else None,
        "left_at": row.left_at.isoformat() if row.left_at else None,
    }


def _parse_email(value: str | None, *, field: str = "email") -> str | None:
    try:
        return normalize_email(value)
    except ValueError as error:
        code = str(error)
        if code == "email_too_long":
            raise RosterRuleError(
                "email_too_long",
                "Email address is too long.",
                field=field,
            ) from error
        raise RosterRuleError(
            "email_invalid",
            "Enter a valid email address, or leave the field blank.",
            field=field,
        ) from error


def _employee_out(row: ReviewEmployee) -> ReviewEmployeeOut:
    origin = row.email_origin
    name_origin = row.name_origin
    parse_status = row.name_parse_status
    verified = bool(row.email_verified) if row.email else False
    eligible = notification_email_eligible(
        email=row.email,
        email_origin=origin,
        email_verified=verified,
    )
    return ReviewEmployeeOut(
        id=row.id,
        employee_id=row.employee_id,
        employee_number=row.employee_number,
        full_name=row.full_name,
        first_name=row.first_name,
        last_name=row.last_name,
        original_imported_name=row.original_imported_name,
        name_origin=name_origin,
        name_origin_label=(
            EMPLOYEE_NAME_ORIGINS.get(name_origin, name_origin) if name_origin else None
        ),
        name_parse_status=parse_status,
        name_parse_status_label=(
            EMPLOYEE_NAME_PARSE_STATUSES.get(parse_status, parse_status)
            if parse_status
            else None
        ),
        employment_organization=row.employment_organization,
        source_system=row.source_system,
        source_system_label=EMPLOYEE_SOURCE_SYSTEMS.get(row.source_system, row.source_system),
        external_source_id=row.external_source_id,
        active=row.active,
        shift=row.shift,
        functional_area=row.functional_area,
        email=row.email,
        email_origin=origin,
        email_origin_label=EMPLOYEE_EMAIL_ORIGINS.get(origin, origin) if origin else None,
        email_available=bool(row.email),
        email_verified=verified,
        email_verification_label="Verified" if verified else "Unverified",
        notification_eligible=eligible,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _group_out(row: ReviewGroup, *, member_count: int | None = None) -> ReviewGroupOut:
    return ReviewGroupOut(
        id=row.id,
        code=row.code,
        name=row.name,
        shift=row.shift,
        shift_label=REVIEW_SHIFTS.get(row.shift, row.shift),
        function=row.function,
        function_label=REVIEW_GROUP_FUNCTIONS.get(row.function, row.function),
        active=row.active,
        description=row.description,
        display_order=row.display_order,
        member_count=member_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _member_out(row: ReviewGroupMember) -> ReviewGroupMemberOut:
    employee = row.employee
    return ReviewGroupMemberOut(
        id=row.id,
        group_id=row.group_id,
        employee_id=row.employee_id,
        employee_public_id=employee.employee_id,
        employee_number=employee.employee_number,
        full_name=employee.full_name,
        source_system=employee.source_system,
        employee_active=employee.active,
        active=row.active,
        joined_at=row.joined_at,
        left_at=row.left_at,
    )


def _audit(
    db: Session,
    *,
    actor: Actor,
    change_set_id: uuid.UUID,
    action: str,
    entity_type: str,
    entity_key: str,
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
                entity_type=entity_type,
                entity_key=entity_key,
                old_value=old_value,
                new_value=new_value,
            )
        ],
    )


def _apply_active_filter(statement: Any, column: Any, active: ActiveFilter | None) -> Any:
    if active == "active":
        return statement.where(column.is_(True))
    if active == "inactive":
        return statement.where(column.is_(False))
    return statement


# --- Employees --------------------------------------------------------------------


def list_employees(
    db: Session,
    *,
    active: ActiveFilter | None = "all",
    q: str | None = None,
    source_system: str | None = None,
    shift: str | None = None,
    functional_area: str | None = None,
) -> ReviewEmployeeListOut:
    statement = select(ReviewEmployee).order_by(ReviewEmployee.full_name, ReviewEmployee.id)
    statement = _apply_active_filter(statement, ReviewEmployee.active, active)
    if source_system:
        statement = statement.where(ReviewEmployee.source_system == source_system.strip().upper())
    if shift:
        statement = statement.where(ReviewEmployee.shift == shift.strip().upper())
    area = functional_area.strip() if functional_area else ""
    if area:
        statement = statement.where(ReviewEmployee.functional_area.ilike(area))
    text = q.strip() if q else ""
    if text:
        pattern = f"%{text}%"
        statement = statement.where(
            or_(
                ReviewEmployee.full_name.ilike(pattern),
                ReviewEmployee.first_name.ilike(pattern),
                ReviewEmployee.last_name.ilike(pattern),
                ReviewEmployee.employee_number.ilike(pattern),
            )
        )
    rows = list(db.scalars(statement))
    return ReviewEmployeeListOut(employees=[_employee_out(row) for row in rows])


def get_employee(db: Session, employee_pk: int) -> ReviewEmployeeOut:
    row = db.get(ReviewEmployee, employee_pk)
    if row is None:
        raise EmployeeNotFoundError(employee_pk)
    return _employee_out(row)


def create_employee(db: Session, request: ReviewEmployeeCreate, actor: Actor) -> ReviewEmployeeOut:
    first_name, last_name, full_name = _names_from_request(
        first_name=request.first_name,
        last_name=request.last_name,
    )
    source_system = _normalize_source(request.source_system)
    employee_number = _opt_text(
        request.employee_number,
        field="employeeNumber",
        max_length=MAX_EMPLOYEE_NUMBER,
        too_long="employee_number_too_long",
    )
    employment_organization = _opt_text(
        request.employment_organization,
        field="employmentOrganization",
        max_length=MAX_EMPLOYEE_ORGANIZATION,
        too_long="employment_organization_too_long",
    )
    external_source_id = _opt_text(
        request.external_source_id,
        field="externalSourceId",
        max_length=MAX_EXTERNAL_SOURCE_ID,
        too_long="external_source_id_too_long",
    )
    shift = _normalize_shift(request.shift)
    functional_area = _opt_text(
        request.functional_area,
        field="functionalArea",
        max_length=MAX_FUNCTIONAL_AREA,
        too_long="functional_area_too_long",
    )
    email = _parse_email(request.email)

    if external_source_id is not None:
        existing = db.scalar(
            select(ReviewEmployee.id).where(
                ReviewEmployee.source_system == source_system,
                ReviewEmployee.external_source_id == external_source_id,
            )
        )
        if existing is not None:
            raise RosterRuleError(
                "external_source_duplicate",
                "An employee with this source system and external identifier already exists.",
                field="externalSourceId",
            )

    row = ReviewEmployee(
        employee_id=uuid.uuid4(),
        employee_number=employee_number,
        full_name=full_name,
        first_name=first_name,
        last_name=last_name,
        original_imported_name=None,
        name_origin="manual",
        name_parse_status="ok",
        employment_organization=employment_organization,
        source_system=source_system,
        external_source_id=external_source_id,
        active=True,
        shift=shift,
        functional_area=functional_area,
        email=email,
        email_origin="manual" if email else None,
        email_verified=False,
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
        raise RosterRuleError(
            "external_source_duplicate",
            "An employee with this source system and external identifier already exists.",
            field="externalSourceId",
        ) from error
    _audit(
        db,
        actor=actor,
        change_set_id=change_set,
        action="create",
        entity_type=EMPLOYEE_ENTITY,
        entity_key=_employee_key(row.id),
        old_value=None,
        new_value=_employee_snapshot(row),
    )
    db.flush()
    return _employee_out(row)


def update_employee(
    db: Session, employee_pk: int, request: ReviewEmployeeUpdate, actor: Actor
) -> ReviewEmployeeOut:
    row = db.get(ReviewEmployee, employee_pk, with_for_update=True)
    if row is None:
        raise EmployeeNotFoundError(employee_pk)

    first_name, last_name, full_name = _names_from_request(
        first_name=request.first_name,
        last_name=request.last_name,
    )
    employee_number = _opt_text(
        request.employee_number,
        field="employeeNumber",
        max_length=MAX_EMPLOYEE_NUMBER,
        too_long="employee_number_too_long",
    )
    employment_organization = _opt_text(
        request.employment_organization,
        field="employmentOrganization",
        max_length=MAX_EMPLOYEE_ORGANIZATION,
        too_long="employment_organization_too_long",
    )
    external_source_id = _opt_text(
        request.external_source_id,
        field="externalSourceId",
        max_length=MAX_EXTERNAL_SOURCE_ID,
        too_long="external_source_id_too_long",
    )
    shift = _normalize_shift(request.shift)
    functional_area = _opt_text(
        request.functional_area,
        field="functionalArea",
        max_length=MAX_FUNCTIONAL_AREA,
        too_long="functional_area_too_long",
    )
    email = _parse_email(request.email)

    if external_source_id is not None:
        conflict = db.scalar(
            select(ReviewEmployee.id).where(
                ReviewEmployee.source_system == row.source_system,
                ReviewEmployee.external_source_id == external_source_id,
                ReviewEmployee.id != row.id,
            )
        )
        if conflict is not None:
            raise RosterRuleError(
                "external_source_duplicate",
                "An employee with this source system and external identifier already exists.",
                field="externalSourceId",
            )

    old = _employee_snapshot(row)
    row.first_name = first_name
    row.last_name = last_name
    row.full_name = full_name
    row.name_origin = "manual"
    row.name_parse_status = "ok"
    row.employee_number = employee_number
    row.employment_organization = employment_organization
    row.external_source_id = external_source_id
    row.shift = shift
    row.functional_area = functional_area
    email_changed = email != row.email
    row.email = email
    row.email_origin = "manual" if email else None
    if not email:
        row.email_verified = False
    elif email_changed:
        # Manual edits reset verification — syntax alone does not prove the mailbox.
        row.email_verified = False
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    new = _employee_snapshot(row)
    if old == new:
        return _employee_out(row)

    change_set = uuid.uuid4()
    try:
        db.flush()
    except IntegrityError as error:
        raise RosterRuleError(
            "external_source_duplicate",
            "An employee with this source system and external identifier already exists.",
            field="externalSourceId",
        ) from error
    _audit(
        db,
        actor=actor,
        change_set_id=change_set,
        action="update",
        entity_type=EMPLOYEE_ENTITY,
        entity_key=_employee_key(row.id),
        old_value=old,
        new_value=new,
    )
    db.flush()
    return _employee_out(row)


def deactivate_employee(db: Session, employee_pk: int, actor: Actor) -> ReviewEmployeeOut:
    return _set_employee_active(db, employee_pk, actor, active=False)


def reactivate_employee(db: Session, employee_pk: int, actor: Actor) -> ReviewEmployeeOut:
    return _set_employee_active(db, employee_pk, actor, active=True)


def _set_employee_active(
    db: Session, employee_pk: int, actor: Actor, *, active: bool
) -> ReviewEmployeeOut:
    row = db.get(ReviewEmployee, employee_pk, with_for_update=True)
    if row is None:
        raise EmployeeNotFoundError(employee_pk)
    if row.active is active:
        return _employee_out(row)
    old = _employee_snapshot(row)
    row.active = active
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    new = _employee_snapshot(row)
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        entity_type=EMPLOYEE_ENTITY,
        entity_key=_employee_key(row.id),
        old_value=old,
        new_value=new,
    )
    db.flush()
    return _employee_out(row)


# --- Groups -----------------------------------------------------------------------


def list_groups(
    db: Session,
    *,
    active: ActiveFilter | None = "all",
    q: str | None = None,
    shift: str | None = None,
    function: str | None = None,
) -> ReviewGroupListOut:
    member_count = (
        select(func.count())
        .select_from(ReviewGroupMember)
        .where(
            ReviewGroupMember.group_id == ReviewGroup.id,
            ReviewGroupMember.active.is_(True),
        )
        .correlate(ReviewGroup)
        .scalar_subquery()
    )
    statement = select(ReviewGroup, member_count).order_by(
        ReviewGroup.display_order, ReviewGroup.code, ReviewGroup.id
    )
    statement = _apply_active_filter(statement, ReviewGroup.active, active)
    if shift:
        statement = statement.where(ReviewGroup.shift == shift.strip().upper())
    if function:
        statement = statement.where(ReviewGroup.function == function.strip().upper())
    text = q.strip() if q else ""
    if text:
        pattern = f"%{text}%"
        statement = statement.where(
            or_(
                ReviewGroup.name.ilike(pattern),
                ReviewGroup.code.ilike(pattern),
                ReviewGroup.description.ilike(pattern),
            )
        )
    rows = list(db.execute(statement))
    return ReviewGroupListOut(
        groups=[_group_out(row, member_count=int(count or 0)) for row, count in rows]
    )


def get_group(
    db: Session, group_id: int, *, include_inactive_members: bool = False
) -> ReviewGroupDetailOut:
    row = db.get(ReviewGroup, group_id)
    if row is None:
        raise GroupNotFoundError(group_id)
    members_statement = (
        select(ReviewGroupMember)
        .where(ReviewGroupMember.group_id == group_id)
        .options(joinedload(ReviewGroupMember.employee))
        .order_by(ReviewGroupMember.id)
    )
    if not include_inactive_members:
        members_statement = members_statement.where(ReviewGroupMember.active.is_(True))
    members = list(db.scalars(members_statement).unique())
    active_count = sum(1 for member in members if member.active)
    base = _group_out(row, member_count=active_count)
    return ReviewGroupDetailOut(
        id=base.id,
        code=base.code,
        name=base.name,
        shift=base.shift,
        shift_label=base.shift_label,
        function=base.function,
        function_label=base.function_label,
        active=base.active,
        description=base.description,
        display_order=base.display_order,
        member_count=base.member_count,
        created_at=base.created_at,
        updated_at=base.updated_at,
        members=[_member_out(member) for member in members],
    )


def create_group(db: Session, request: ReviewGroupCreate, actor: Actor) -> ReviewGroupOut:
    code = _normalize_group_code(request.code)
    name = _normalize_group_name(request.name)
    shift = _normalize_shift(request.shift)
    if shift is None:
        raise RosterRuleError("shift_required", "Choose a shift.", field="shift")
    function = _normalize_function(request.function)
    description = _opt_text(
        request.description,
        field="description",
        max_length=MAX_REVIEW_GROUP_DESCRIPTION,
        too_long="description_too_long",
    )

    existing = db.scalar(select(ReviewGroup.id).where(ReviewGroup.code == code))
    if existing is not None:
        raise RosterRuleError(
            "code_duplicate",
            f"Group code {code} already exists.",
            field="code",
        )

    row = ReviewGroup(
        code=code,
        name=name,
        shift=shift,
        function=function,
        active=True,
        description=description,
        display_order=request.display_order,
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
        raise RosterRuleError(
            "code_duplicate",
            f"Group code {code} already exists.",
            field="code",
        ) from error
    _audit(
        db,
        actor=actor,
        change_set_id=change_set,
        action="create",
        entity_type=GROUP_ENTITY,
        entity_key=_group_key(row.id),
        old_value=None,
        new_value=_group_snapshot(row),
    )
    db.flush()
    return _group_out(row, member_count=0)


def update_group(
    db: Session, group_id: int, request: ReviewGroupUpdate, actor: Actor
) -> ReviewGroupOut:
    row = db.get(ReviewGroup, group_id, with_for_update=True)
    if row is None:
        raise GroupNotFoundError(group_id)

    name = _normalize_group_name(request.name)
    shift = _normalize_shift(request.shift)
    if shift is None:
        raise RosterRuleError("shift_required", "Choose a shift.", field="shift")
    function = _normalize_function(request.function)
    description = _opt_text(
        request.description,
        field="description",
        max_length=MAX_REVIEW_GROUP_DESCRIPTION,
        too_long="description_too_long",
    )

    old = _group_snapshot(row)
    row.name = name
    row.shift = shift
    row.function = function
    row.description = description
    row.display_order = request.display_order
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    new = _group_snapshot(row)
    if old == new:
        return _group_out(row)

    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        entity_type=GROUP_ENTITY,
        entity_key=_group_key(row.id),
        old_value=old,
        new_value=new,
    )
    db.flush()
    return _group_out(row)


def deactivate_group(db: Session, group_id: int, actor: Actor) -> ReviewGroupOut:
    return _set_group_active(db, group_id, actor, active=False)


def reactivate_group(db: Session, group_id: int, actor: Actor) -> ReviewGroupOut:
    return _set_group_active(db, group_id, actor, active=True)


def _set_group_active(db: Session, group_id: int, actor: Actor, *, active: bool) -> ReviewGroupOut:
    row = db.get(ReviewGroup, group_id, with_for_update=True)
    if row is None:
        raise GroupNotFoundError(group_id)
    if row.active is active:
        return _group_out(row)
    old = _group_snapshot(row)
    row.active = active
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    new = _group_snapshot(row)
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        entity_type=GROUP_ENTITY,
        entity_key=_group_key(row.id),
        old_value=old,
        new_value=new,
    )
    db.flush()
    return _group_out(row)


def add_group_member(
    db: Session, group_id: int, request: ReviewGroupMemberAdd, actor: Actor
) -> ReviewGroupMemberOut:
    group = db.get(ReviewGroup, group_id, with_for_update=True)
    if group is None:
        raise GroupNotFoundError(group_id)
    employee = db.get(ReviewEmployee, request.employee_id, with_for_update=True)
    if employee is None:
        raise EmployeeNotFoundError(request.employee_id)

    existing = db.scalar(
        select(ReviewGroupMember)
        .where(
            ReviewGroupMember.group_id == group_id,
            ReviewGroupMember.employee_id == request.employee_id,
        )
        .with_for_update()
    )
    change_set = uuid.uuid4()
    if existing is not None:
        if existing.active:
            raise RosterRuleError(
                "membership_duplicate",
                "This employee is already an active member of the group.",
                field="employeeId",
            )
        old = _member_snapshot(existing)
        existing.active = True
        existing.left_at = None
        existing.joined_at = actor.now
        existing.updated_at = actor.now
        existing.updated_by = actor.actor_id
        new = _member_snapshot(existing)
        _audit(
            db,
            actor=actor,
            change_set_id=change_set,
            action="update",
            entity_type=MEMBER_ENTITY,
            entity_key=_member_key(existing.id),
            old_value=old,
            new_value=new,
        )
        db.flush()
        existing.employee = employee
        return _member_out(existing)

    row = ReviewGroupMember(
        group_id=group_id,
        employee_id=request.employee_id,
        active=True,
        joined_at=actor.now,
        left_at=None,
        created_at=actor.now,
        created_by=actor.actor_id,
        updated_at=actor.now,
        updated_by=actor.actor_id,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as error:
        raise RosterRuleError(
            "membership_duplicate",
            "This employee is already an active member of the group.",
            field="employeeId",
        ) from error
    _audit(
        db,
        actor=actor,
        change_set_id=change_set,
        action="create",
        entity_type=MEMBER_ENTITY,
        entity_key=_member_key(row.id),
        old_value=None,
        new_value=_member_snapshot(row),
    )
    db.flush()
    row.employee = employee
    return _member_out(row)


def remove_group_member(
    db: Session, group_id: int, member_id: int, actor: Actor
) -> ReviewGroupMemberOut:
    row = db.scalar(
        select(ReviewGroupMember)
        .where(
            ReviewGroupMember.id == member_id,
            ReviewGroupMember.group_id == group_id,
        )
        .with_for_update()
    )
    if row is None:
        raise MemberNotFoundError(member_id)
    employee = db.get(ReviewEmployee, row.employee_id)
    if employee is None:
        raise EmployeeNotFoundError(row.employee_id)
    row.employee = employee
    if not row.active:
        return _member_out(row)

    old = _member_snapshot(row)
    row.active = False
    row.left_at = actor.now
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    new = _member_snapshot(row)
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        entity_type=MEMBER_ENTITY,
        entity_key=_member_key(row.id),
        old_value=old,
        new_value=new,
    )
    db.flush()
    return _member_out(row)


_VALIDATION_STATUS_LABELS: dict[str, str] = {
    "ok": "Ready",
    "ambiguous": "Ambiguous name",
    "missing_name": "Missing name",
    "invalid": "Invalid",
    "duplicate": "Duplicate address",
    "has_email": "Already has email",
}


def preview_generate_missing_emails(db: Session) -> GenerateMissingEmailsPreviewOut:
    """Preview LCY-convention emails for roster rows that currently lack an address.

    Does not write. Does not send notifications.
    """
    rows = list(
        db.scalars(
            select(ReviewEmployee)
            .where(ReviewEmployee.email.is_(None))
            .order_by(ReviewEmployee.last_name, ReviewEmployee.first_name, ReviewEmployee.id)
        ).all()
    )
    occupied = {
        email
        for email in db.scalars(
            select(ReviewEmployee.email).where(ReviewEmployee.email.is_not(None))
        ).all()
        if email
    }
    proposed_in_batch: dict[str, int] = {}
    preview_rows: list[GenerateMissingEmailsPreviewRowOut] = []
    proposable = 0
    ambiguous = 0
    conflict = 0

    for row in rows:
        proposal = propose_lcy_email(first_name=row.first_name, last_name=row.last_name)
        status = proposal.status
        reason = proposal.reason
        proposed = proposal.email
        selectable = False

        if status == "ok" and proposed:
            if proposed in occupied:
                status = "duplicate"
                reason = "Another roster employee already uses this address."
                conflict += 1
            elif proposed in proposed_in_batch:
                status = "duplicate"
                reason = (
                    "Another employee in this preview would receive the same address."
                )
                conflict += 1
            else:
                proposed_in_batch[proposed] = row.id
                selectable = True
                proposable += 1
        elif status == "ambiguous":
            ambiguous += 1
        elif status in {"missing_name", "invalid"}:
            ambiguous += 1

        preview_rows.append(
            GenerateMissingEmailsPreviewRowOut(
                employee_id=row.id,
                employee_public_id=row.employee_id,
                employee_number=row.employee_number,
                full_name=row.full_name,
                first_name=row.first_name,
                last_name=row.last_name,
                existing_email=None,
                existing_email_origin=None,
                existing_email_origin_label=None,
                proposed_email=proposed,
                validation_status=status,
                validation_status_label=_VALIDATION_STATUS_LABELS.get(status, status),
                validation_reason=reason,
                selectable=selectable,
            )
        )

    return GenerateMissingEmailsPreviewOut(
        total_missing=len(rows),
        proposable_count=proposable,
        ambiguous_count=ambiguous,
        conflict_count=conflict,
        rows=preview_rows,
    )


def apply_generated_emails(
    db: Session,
    request: GenerateMissingEmailsApplyIn,
    actor: Actor,
) -> GenerateMissingEmailsApplyOut:
    """Apply administrator-approved generated emails. Never overwrites existing addresses."""
    results: list[GenerateMissingEmailApplyResultOut] = []
    applied = 0
    skipped = 0
    change_set = uuid.uuid4()
    claimed_in_batch: set[str] = set()

    for item in request.items:
        row = db.get(ReviewEmployee, item.employee_id, with_for_update=True)
        if row is None:
            skipped += 1
            results.append(
                GenerateMissingEmailApplyResultOut(
                    employee_id=item.employee_id,
                    full_name="(unknown)",
                    email=None,
                    outcome="not_found",
                    outcome_label="Not found",
                    detail="Employee was not found on the roster.",
                )
            )
            continue

        if row.email:
            skipped += 1
            results.append(
                GenerateMissingEmailApplyResultOut(
                    employee_id=row.id,
                    full_name=row.full_name,
                    email=row.email,
                    outcome="skipped_has_email",
                    outcome_label="Already has email",
                    detail="Existing addresses are never overwritten by generation.",
                )
            )
            continue

        try:
            email = _parse_email(item.email)
        except RosterRuleError as error:
            skipped += 1
            results.append(
                GenerateMissingEmailApplyResultOut(
                    employee_id=row.id,
                    full_name=row.full_name,
                    email=None,
                    outcome="invalid",
                    outcome_label="Invalid email",
                    detail=error.message,
                )
            )
            continue

        if email is None:
            skipped += 1
            results.append(
                GenerateMissingEmailApplyResultOut(
                    employee_id=row.id,
                    full_name=row.full_name,
                    email=None,
                    outcome="invalid",
                    outcome_label="Invalid email",
                    detail="Email address is required.",
                )
            )
            continue

        if email in claimed_in_batch:
            skipped += 1
            results.append(
                GenerateMissingEmailApplyResultOut(
                    employee_id=row.id,
                    full_name=row.full_name,
                    email=email,
                    outcome="duplicate",
                    outcome_label="Duplicate address",
                    detail="This address was already claimed in this apply batch.",
                )
            )
            continue

        conflict = db.scalar(
            select(ReviewEmployee.id).where(
                ReviewEmployee.email == email,
                ReviewEmployee.id != row.id,
            )
        )
        if conflict is not None:
            skipped += 1
            results.append(
                GenerateMissingEmailApplyResultOut(
                    employee_id=row.id,
                    full_name=row.full_name,
                    email=email,
                    outcome="duplicate",
                    outcome_label="Duplicate address",
                    detail="Another roster employee already uses this address.",
                )
            )
            continue

        old = _employee_snapshot(row)
        # Preserve identity: UUID, OH external id, shift, function untouched.
        row.email = email
        row.email_origin = "generated"
        row.email_verified = False
        row.updated_at = actor.now
        row.updated_by = actor.actor_id
        claimed_in_batch.add(email)
        _audit(
            db,
            actor=actor,
            change_set_id=change_set,
            action="update",
            entity_type=EMPLOYEE_ENTITY,
            entity_key=_employee_key(row.id),
            old_value=old,
            new_value=_employee_snapshot(row),
        )
        applied += 1
        results.append(
            GenerateMissingEmailApplyResultOut(
                employee_id=row.id,
                full_name=row.full_name,
                email=email,
                outcome="applied",
                outcome_label="Applied",
                detail="Generated address saved as unverified. No notification was sent.",
            )
        )

    db.flush()
    return GenerateMissingEmailsApplyOut(
        applied_count=applied,
        skipped_count=skipped,
        results=results,
    )


def verify_employee_email(
    db: Session,
    employee_pk: int,
    *,
    confirm: bool,
    actor: Actor,
) -> ReviewEmployeeOut:
    """Mark a roster email verified after administrator confirmation.

    Does not send mail. Verification is independent of syntactic validity.
    """
    if not confirm:
        raise RosterRuleError(
            "confirmation_required",
            "Set confirm=true after confirming the mailbox exists.",
            field="confirm",
        )
    row = db.get(ReviewEmployee, employee_pk, with_for_update=True)
    if row is None:
        raise EmployeeNotFoundError(employee_pk)
    if not row.email:
        raise RosterRuleError(
            "email_missing",
            "This employee has no email address to verify.",
            field="email",
        )
    if row.email_verified:
        return _employee_out(row)

    old = _employee_snapshot(row)
    row.email_verified = True
    row.updated_at = actor.now
    row.updated_by = actor.actor_id
    _audit(
        db,
        actor=actor,
        change_set_id=uuid.uuid4(),
        action="update",
        entity_type=EMPLOYEE_ENTITY,
        entity_key=_employee_key(row.id),
        old_value=old,
        new_value=_employee_snapshot(row),
    )
    db.flush()
    return _employee_out(row)
