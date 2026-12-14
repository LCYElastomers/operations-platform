"""Department workspace scoping for Document Control list/tracker queries.

``production`` → department.code = PROD
``departments`` → department.code != PROD (includes plant-wide and other depts)
``all`` → no department-code restriction (plant-wide overview)
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.sql import ColumnElement

from app.documents.models import Department
from app.documents.reference import PRODUCTION_DEPARTMENT_CODE, DepartmentScope


def apply_department_scope(
    statement: Any,
    *,
    department_scope: DepartmentScope = "all",
    department_code_column: ColumnElement[str] | None = None,
) -> Any:
    column = department_code_column if department_code_column is not None else Department.code
    if department_scope == "production":
        return statement.where(column == PRODUCTION_DEPARTMENT_CODE)
    if department_scope == "departments":
        return statement.where(column != PRODUCTION_DEPARTMENT_CODE)
    return statement


def parse_department_scope(value: str | None) -> DepartmentScope:
    if value is None or value.strip() == "":
        return "all"
    normalized = value.strip().casefold()
    if normalized in {"all", "production", "departments"}:
        return normalized  # type: ignore[return-value]
    raise ValueError(f"Invalid departmentScope: {value!r}")
