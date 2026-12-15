"""Resolve roster employees from groups, shifts, functions, and individuals.

Dynamic shift/function filters expand active employees without requiring new
review groups. Overlapping selections are de-duplicated. Inactive employees
are excluded from new assignments. Historical assignment rows are unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.documents.email_generation import notification_email_eligible
from app.documents.email_util import normalize_email
from app.documents.models import ReviewEmployee, ReviewGroup, ReviewGroupMember
from app.documents.reference import REVIEW_GROUP_FUNCTIONS, REVIEW_SHIFTS
from app.documents.schemas import (
    AssignmentPreviewEmployeeOut,
    AssignmentPreviewOut,
    AssignmentSelectionIn,
)


class SelectionRuleError(ValueError):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


@dataclass
class ResolvedSelection:
    employees: dict[int, ReviewEmployee] = field(default_factory=dict)
    group_ids: list[int] = field(default_factory=list)
    shifts: list[str] = field(default_factory=list)
    functions: list[str] = field(default_factory=list)
    shift_function_pairs: list[tuple[str, str]] = field(default_factory=list)
    employee_ids: list[int] = field(default_factory=list)
    selection_labels: list[str] = field(default_factory=list)

    @property
    def employee_id_list(self) -> list[int]:
        return sorted(self.employees.keys())


def _unique_preserve(values: list[str] | list[int]) -> list:
    seen: set = set()
    out: list = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out


def _normalize_shifts(values: list[str]) -> list[str]:
    out: list[str] = []
    for raw in values:
        code = (raw or "").strip().upper()
        if not code:
            continue
        if code not in REVIEW_SHIFTS:
            raise SelectionRuleError(
                "shift_invalid",
                "Shift filters must be A, B, C, or D.",
                field="shifts",
            )
        out.append(code)
    return _unique_preserve(out)


def _normalize_functions(values: list[str]) -> list[str]:
    out: list[str] = []
    for raw in values:
        code = (raw or "").strip().upper()
        if not code:
            continue
        if code not in REVIEW_GROUP_FUNCTIONS:
            raise SelectionRuleError(
                "function_invalid",
                "Function filters must be Finishing, Reaction, or Supervisor.",
                field="functions",
            )
        out.append(code)
    return _unique_preserve(out)


def _normalize_pairs(pairs: list[tuple[str, str]] | list) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for pair in pairs:
        if hasattr(pair, "shift") and hasattr(pair, "function"):
            shift_raw = pair.shift
            function_raw = pair.function
        elif isinstance(pair, dict):
            shift_raw = pair.get("shift")
            function_raw = pair.get("function")
        else:
            shift_raw, function_raw = pair
        shifts = _normalize_shifts([str(shift_raw)])
        functions = _normalize_functions([str(function_raw)])
        if not shifts or not functions:
            continue
        key = (shifts[0], functions[0])
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def _function_match_values(codes: list[str]) -> list[str]:
    values: list[str] = []
    for code in codes:
        values.append(code)
        label = REVIEW_GROUP_FUNCTIONS.get(code)
        if label:
            values.append(label)
            values.append(label.upper())
            values.append(label.lower())
            values.append(label.title())
    return _unique_preserve(values)


def _merge_employees(target: dict[int, ReviewEmployee], rows: list[ReviewEmployee]) -> None:
    for row in rows:
        if not row.active:
            continue
        target[row.id] = row


def _employees_by_ids(db: Session, employee_ids: list[int]) -> dict[int, ReviewEmployee]:
    unique = _unique_preserve(employee_ids)
    if not unique:
        return {}
    rows = list(
        db.scalars(select(ReviewEmployee).where(ReviewEmployee.id.in_(unique)).with_for_update())
    )
    found = {row.id: row for row in rows}
    missing = [employee_id for employee_id in unique if employee_id not in found]
    if missing:
        raise SelectionRuleError(
            "employee_not_found",
            "One or more selected employees were not found.",
            field="employeeIds",
        )
    inactive = [row.full_name for row in found.values() if not row.active]
    if inactive:
        raise SelectionRuleError(
            "employee_inactive",
            f"Reactivate inactive employees before assigning: {', '.join(inactive)}.",
            field="employeeIds",
        )
    return found


def _employees_via_groups(
    db: Session,
    *,
    group_ids: list[int] | None = None,
    shifts: list[str] | None = None,
    functions: list[str] | None = None,
    pairs: list[tuple[str, str]] | None = None,
) -> list[ReviewEmployee]:
    statement = (
        select(ReviewEmployee)
        .join(ReviewGroupMember, ReviewGroupMember.employee_id == ReviewEmployee.id)
        .join(ReviewGroup, ReviewGroup.id == ReviewGroupMember.group_id)
        .where(
            ReviewEmployee.active.is_(True),
            ReviewGroupMember.active.is_(True),
            ReviewGroup.active.is_(True),
        )
    )
    clauses = []
    if group_ids:
        clauses.append(ReviewGroup.id.in_(group_ids))
    if shifts:
        clauses.append(ReviewGroup.shift.in_(shifts))
    if functions:
        clauses.append(ReviewGroup.function.in_(functions))
    if pairs:
        pair_clauses = [
            (ReviewGroup.shift == shift) & (ReviewGroup.function == function)
            for shift, function in pairs
        ]
        clauses.append(or_(*pair_clauses))
    if not clauses:
        return []
    statement = statement.where(or_(*clauses))
    return list(db.scalars(statement.distinct()))


def _employees_by_shift_attr(db: Session, shifts: list[str]) -> list[ReviewEmployee]:
    if not shifts:
        return []
    return list(
        db.scalars(
            select(ReviewEmployee).where(
                ReviewEmployee.active.is_(True),
                ReviewEmployee.shift.in_(shifts),
            )
        )
    )


def _employees_by_function_attr(db: Session, functions: list[str]) -> list[ReviewEmployee]:
    if not functions:
        return []
    match_values = _function_match_values(functions)
    # Case-insensitive match against code and label variants.
    return list(
        db.scalars(
            select(ReviewEmployee).where(
                ReviewEmployee.active.is_(True),
                ReviewEmployee.functional_area.is_not(None),
                or_(
                    *[
                        ReviewEmployee.functional_area.ilike(value)
                        for value in match_values
                    ]
                ),
            )
        )
    )


def _employees_by_pairs_attr(
    db: Session, pairs: list[tuple[str, str]]
) -> list[ReviewEmployee]:
    if not pairs:
        return []
    clauses = []
    for shift, function in pairs:
        match_values = _function_match_values([function])
        clauses.append(
            (ReviewEmployee.shift == shift)
            & ReviewEmployee.functional_area.is_not(None)
            & or_(*[ReviewEmployee.functional_area.ilike(value) for value in match_values])
        )
    return list(
        db.scalars(
            select(ReviewEmployee).where(ReviewEmployee.active.is_(True), or_(*clauses))
        )
    )


def _selection_labels(
    *,
    groups: list[ReviewGroup],
    shifts: list[str],
    functions: list[str],
    pairs: list[tuple[str, str]],
    individual_count: int,
) -> list[str]:
    labels: list[str] = []
    for shift in shifts:
        labels.append(f"All {REVIEW_SHIFTS.get(shift, shift)}")
    for function in functions:
        labels.append(f"All {REVIEW_GROUP_FUNCTIONS.get(function, function)}")
    for shift, function in pairs:
        labels.append(
            f"{REVIEW_SHIFTS.get(shift, shift)} · "
            f"{REVIEW_GROUP_FUNCTIONS.get(function, function)}"
        )
    for group in groups:
        labels.append(group.name)
    if individual_count:
        labels.append(
            f"{individual_count} additional employee"
            f"{'' if individual_count == 1 else 's'}"
        )
    return labels


def resolve_selection(db: Session, selection: AssignmentSelectionIn) -> ResolvedSelection:
    """Expand groups/filters/individuals into unique active employees."""
    group_ids = _unique_preserve(list(selection.group_ids))
    shifts = _normalize_shifts(list(selection.shifts))
    functions = _normalize_functions(list(selection.functions))
    pairs = _normalize_pairs(list(selection.shift_function_pairs))
    employee_ids = _unique_preserve(list(selection.employee_ids))

    if not group_ids and not shifts and not functions and not pairs and not employee_ids:
        raise SelectionRuleError(
            "assignees_required",
            "Select individuals, groups, shifts, or functions.",
            field="employeeIds",
        )

    groups: list[ReviewGroup] = []
    if group_ids:
        groups = list(
            db.scalars(select(ReviewGroup).where(ReviewGroup.id.in_(group_ids)).with_for_update())
        )
        found_ids = {row.id for row in groups}
        missing = [group_id for group_id in group_ids if group_id not in found_ids]
        if missing:
            raise SelectionRuleError(
                "group_not_found",
                "One or more selected review groups were not found.",
                field="groupIds",
            )
        inactive = [row.name for row in groups if not row.active]
        if inactive:
            raise SelectionRuleError(
                "group_inactive",
                f"Reactivate inactive groups before assigning: {', '.join(inactive)}.",
                field="groupIds",
            )

    employees: dict[int, ReviewEmployee] = {}
    _merge_employees(
        employees,
        _employees_via_groups(
            db,
            group_ids=group_ids or None,
            shifts=shifts or None,
            functions=functions or None,
            pairs=pairs or None,
        ),
    )
    _merge_employees(employees, _employees_by_shift_attr(db, shifts))
    _merge_employees(employees, _employees_by_function_attr(db, functions))
    _merge_employees(employees, _employees_by_pairs_attr(db, pairs))
    _merge_employees(employees, list(_employees_by_ids(db, employee_ids).values()))

    # Explicit individuals already validated; group/filter expansion may still be empty.
    if not employees:
        raise SelectionRuleError(
            "assignees_required",
            "Select at least one active employee, or a group/filter with active members.",
            field="employeeIds",
        )

    return ResolvedSelection(
        employees=employees,
        group_ids=group_ids,
        shifts=shifts,
        functions=functions,
        shift_function_pairs=pairs,
        employee_ids=employee_ids,
        selection_labels=_selection_labels(
            groups=groups,
            shifts=shifts,
            functions=functions,
            pairs=pairs,
            individual_count=len(employee_ids),
        ),
    )


def preview_selection(
    db: Session,
    selection: AssignmentSelectionIn,
    *,
    assignment_date: str | None = None,
    due_date: str | None = None,
) -> AssignmentPreviewOut:
    resolved = resolve_selection(db, selection)
    with_email = 0
    without_email = 0
    unverified_generated = 0
    preview_employees: list[AssignmentPreviewEmployeeOut] = []
    for employee in sorted(resolved.employees.values(), key=lambda row: (row.full_name, row.id)):
        try:
            email = normalize_email(employee.email)
        except ValueError:
            email = None
        has_email = email is not None
        verified = bool(employee.email_verified) if has_email else False
        eligible = notification_email_eligible(
            email=email,
            email_origin=employee.email_origin,
            email_verified=verified,
        )
        if has_email:
            with_email += 1
        else:
            without_email += 1
        if has_email and employee.email_origin == "generated" and not verified:
            unverified_generated += 1
        preview_employees.append(
            AssignmentPreviewEmployeeOut(
                id=employee.id,
                full_name=employee.full_name,
                employee_number=employee.employee_number,
                shift=employee.shift,
                shift_label=REVIEW_SHIFTS.get(employee.shift or "", employee.shift),
                functional_area=employee.functional_area,
                email=email,
                email_available=has_email,
                email_origin=employee.email_origin,
                email_verified=verified,
                notification_eligible=eligible,
                active=employee.active,
            )
        )
    return AssignmentPreviewOut(
        selection_labels=resolved.selection_labels,
        unique_employee_count=len(preview_employees),
        with_email_count=with_email,
        without_email_count=without_email,
        unverified_generated_count=unverified_generated,
        assignment_date=assignment_date,
        due_date=due_date,
        employees=preview_employees,
        group_ids=resolved.group_ids,
        shifts=resolved.shifts,
        functions=resolved.functions,
        employee_ids=resolved.employee_ids,
    )
