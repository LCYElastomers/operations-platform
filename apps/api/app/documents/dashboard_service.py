"""Document Control compliance dashboard (DOCCTRL-050 / DOCCTRL-050A).

Aggregates active controlled documents and completed review records. Schedule
compliance is computed dynamically from ``due_next``; workflow status is tracked
separately. Archived documents are excluded from active metrics.
"""

from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth import people
from app.documents.models import ControlledDocument, Department, DocumentReview
from app.documents.reference import (
    DUE_SOON_DAYS,
    OPEN_REVIEW_STATUSES,
    PRODUCTION_DEPARTMENT_CODE,
    REVIEW_COMPLIANCE_LABELS,
    REVIEW_STATUSES,
    DepartmentScope,
    ReviewComplianceCode,
)
from app.documents.register_service import review_compliance
from app.documents.review_service import _days_until_due, _names_for_reviews
from app.documents.schemas import (
    ComplianceDashboardOut,
    ComplianceSliceOut,
    DashboardDocumentItemOut,
    DashboardKpisOut,
    DepartmentComplianceOut,
    MonthCountOut,
)
from app.safety.site_calendar import SITE_TIME_ZONE, site_today

ComplianceFilter = Literal["all", "current", "due_soon", "overdue", "unscheduled"]

_COMPLIANCE_ORDER: tuple[ReviewComplianceCode, ...] = (
    "current",
    "due_soon",
    "overdue",
    "unscheduled",
)
_SORT_RANK = {"overdue": 0, "due_soon": 1, "current": 2, "unscheduled": 3}


def _month_label(year: int, month: int) -> str:
    return f"{calendar.month_abbr[month]} {year}"


def _month_start(year: int, month: int) -> dt.date:
    return dt.date(year, month, 1)


def _add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def _parse_year_month(value: str | None) -> tuple[int, int] | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        year_text, month_text = text.split("-", 1)
        year = int(year_text)
        month = int(month_text)
    except ValueError:
        return None
    if year < 2000 or year > 2100 or month < 1 or month > 12:
        return None
    return year, month


def _site_date(moment: dt.datetime) -> dt.date:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.UTC)
    return moment.astimezone(SITE_TIME_ZONE).date()


def _percent(count: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((count * 100.0) / total, 1)


def build_compliance_dashboard(
    db: Session,
    *,
    q: str | None = None,
    department_id: int | None = None,
    classification_id: int | None = None,
    document_type: str | None = None,
    review_compliance_filter: ComplianceFilter = "all",
    awaiting_approval: bool = False,
    awaiting_assignment: bool = False,
    assigned_reviewer_user_id: str | None = None,
    due_month: str | None = None,
    completed_month: str | None = None,
    department_scope: DepartmentScope = "all",
    today: dt.date | None = None,
) -> ComplianceDashboardOut:
    from app.documents.department_scope import apply_department_scope

    as_of = today or site_today(dt.datetime.now(dt.UTC))
    due_month_key = _parse_year_month(due_month)
    completed_month_key = _parse_year_month(completed_month)
    reviewer_id = (assigned_reviewer_user_id.strip() if assigned_reviewer_user_id else "") or None

    open_review_id_sq = (
        select(DocumentReview.id)
        .where(
            DocumentReview.document_id == ControlledDocument.id,
            DocumentReview.status.in_(OPEN_REVIEW_STATUSES),
        )
        .order_by(DocumentReview.id.desc())
        .limit(1)
        .correlate(ControlledDocument)
        .scalar_subquery()
    )
    statement = (
        select(ControlledDocument, open_review_id_sq.label("open_review_id"))
        .options(joinedload(ControlledDocument.department))
        .join(ControlledDocument.department)
        .where(ControlledDocument.status == "active")
    )
    statement = apply_department_scope(
        statement, department_scope=department_scope, department_code_column=Department.code
    )
    if department_id is not None:
        statement = statement.where(ControlledDocument.department_id == department_id)
    if classification_id is not None:
        statement = statement.where(ControlledDocument.classification_id == classification_id)
    if document_type:
        statement = statement.where(ControlledDocument.document_type == document_type)
    needle = q.strip() if q else ""
    if needle:
        pattern = f"%{needle}%"
        statement = statement.where(
            ControlledDocument.document_number.ilike(pattern)
            | ControlledDocument.title.ilike(pattern)
        )

    rows = list(db.execute(statement).unique())
    open_ids = [review_id for _doc, review_id in rows if review_id is not None]
    reviews_by_id: dict[int, DocumentReview] = {}
    if open_ids:
        loaded = list(
            db.scalars(
                select(DocumentReview)
                .where(DocumentReview.id.in_(open_ids))
                .options(joinedload(DocumentReview.actions))
            ).unique()
        )
        reviews_by_id = {row.id: row for row in loaded}
    names = _names_for_reviews(db, list(reviews_by_id.values()))

    items: list[DashboardDocumentItemOut] = []
    compliance_counts: dict[str, int] = {code: 0 for code in _COMPLIANCE_ORDER}
    awaiting_approval_count = 0
    awaiting_assignment_count = 0
    dept_buckets: dict[int, dict[str, int]] = defaultdict(
        lambda: {code: 0 for code in _COMPLIANCE_ORDER}
    )
    upcoming: dict[tuple[int, int], int] = defaultdict(int)
    horizon_end = _add_months(as_of.year, as_of.month, 11)
    horizon_end_date = dt.date(
        horizon_end[0],
        horizon_end[1],
        calendar.monthrange(horizon_end[0], horizon_end[1])[1],
    )

    completed_document_ids: set[int] | None = None
    if completed_month_key is not None:
        year, month = completed_month_key
        month_start = _month_start(year, month)
        next_year, next_month = _add_months(year, month, 1)
        month_end = _month_start(next_year, next_month)
        start_dt = dt.datetime(
            month_start.year, month_start.month, month_start.day, tzinfo=SITE_TIME_ZONE
        ).astimezone(dt.UTC)
        end_dt = dt.datetime(
            month_end.year, month_end.month, month_end.day, tzinfo=SITE_TIME_ZONE
        ).astimezone(dt.UTC)
        completed_statement = (
            select(DocumentReview.document_id)
            .join(ControlledDocument, ControlledDocument.id == DocumentReview.document_id)
            .join(Department, Department.id == ControlledDocument.department_id)
            .where(
                DocumentReview.status == "completed",
                DocumentReview.completed_at.is_not(None),
                DocumentReview.completed_at >= start_dt,
                DocumentReview.completed_at < end_dt,
                ControlledDocument.status == "active",
            )
        )
        completed_statement = apply_department_scope(
            completed_statement,
            department_scope=department_scope,
            department_code_column=Department.code,
        )
        if department_id is not None:
            completed_statement = completed_statement.where(
                ControlledDocument.department_id == department_id
            )
        if classification_id is not None:
            completed_statement = completed_statement.where(
                ControlledDocument.classification_id == classification_id
            )
        if document_type:
            completed_statement = completed_statement.where(
                ControlledDocument.document_type == document_type
            )
        completed_document_ids = set(db.scalars(completed_statement).all())

    for document, open_review_id in rows:
        department = document.department
        compliance = review_compliance(document.due_next, today=as_of)
        compliance_counts[compliance] += 1
        dept_buckets[department.id][compliance] += 1
        days_until, days_overdue = _days_until_due(document.due_next, today=as_of)
        open_review = reviews_by_id.get(open_review_id) if open_review_id is not None else None
        if open_review is not None and open_review.status == "pending_approval":
            awaiting_approval_count += 1
        if open_review is None:
            awaiting_assignment_count += 1
        if document.due_next is not None:
            key = (document.due_next.year, document.due_next.month)
            if as_of <= document.due_next <= horizon_end_date:
                upcoming[key] += 1

        item = DashboardDocumentItemOut(
            document_id=document.id,
            document_number=document.document_number,
            title=document.title,
            document_type=document.document_type,
            department_id=department.id,
            department_code=department.code,
            department_name=department.name,
            classification_id=document.classification_id,
            review_frequency_days=document.review_frequency_days,
            due_next=document.due_next,
            last_completed_on=document.last_completed_on,
            review_compliance=compliance,
            review_compliance_label=REVIEW_COMPLIANCE_LABELS[compliance],
            days_until_due=days_until,
            days_overdue=days_overdue,
            sharepoint_url=document.sharepoint_url,
            open_review_id=open_review.id if open_review else None,
            open_review_status=open_review.status if open_review else None,
            open_review_status_label=(REVIEW_STATUSES[open_review.status] if open_review else None),
            assigned_reviewer_user_id=(
                open_review.assigned_reviewer_user_id if open_review else None
            ),
            assigned_reviewer_name=(
                people.actor_label(open_review.assigned_reviewer_user_id, names)
                if open_review
                else None
            ),
            review_due_date=open_review.due_date if open_review else None,
        )

        if review_compliance_filter != "all" and item.review_compliance != review_compliance_filter:
            continue
        if awaiting_approval and (
            item.open_review_status is None or item.open_review_status != "pending_approval"
        ):
            continue
        if awaiting_assignment and item.open_review_id is not None:
            continue
        if reviewer_id is not None and item.assigned_reviewer_user_id != reviewer_id:
            continue
        if due_month_key is not None and (
            item.due_next is None or (item.due_next.year, item.due_next.month) != due_month_key
        ):
            continue
        if completed_document_ids is not None and item.document_id not in completed_document_ids:
            continue
        items.append(item)

    items.sort(
        key=lambda row: (
            _SORT_RANK.get(row.review_compliance, 9),
            row.due_next or dt.date.max,
            row.document_number.lower(),
            row.document_id,
        )
    )

    total_active = sum(compliance_counts.values())
    kpis = DashboardKpisOut(
        total_active=total_active,
        current=compliance_counts["current"],
        due_soon=compliance_counts["due_soon"],
        overdue=compliance_counts["overdue"],
        unscheduled=compliance_counts["unscheduled"],
        awaiting_approval=awaiting_approval_count,
        awaiting_assignment=awaiting_assignment_count,
    )
    compliance = [
        ComplianceSliceOut(
            code=code,
            label=REVIEW_COMPLIANCE_LABELS[code],
            count=compliance_counts[code],
            percent=_percent(compliance_counts[code], total_active),
        )
        for code in _COMPLIANCE_ORDER
    ]

    upcoming_by_month: list[MonthCountOut] = []
    for offset in range(12):
        year, month = _add_months(as_of.year, as_of.month, offset)
        upcoming_by_month.append(
            MonthCountOut(
                year=year,
                month=month,
                label=_month_label(year, month),
                count=upcoming.get((year, month), 0),
            )
        )

    departments = list(
        db.scalars(select(Department).order_by(Department.display_order, Department.code))
    )
    by_department: list[DepartmentComplianceOut] = []
    for department in departments:
        if department_scope == "production" and department.code != PRODUCTION_DEPARTMENT_CODE:
            continue
        if department_scope == "departments" and department.code == PRODUCTION_DEPARTMENT_CODE:
            continue
        bucket = dept_buckets.get(department.id, {code: 0 for code in _COMPLIANCE_ORDER})
        total = sum(bucket.values())
        if total == 0 and department_scope != "all":
            continue
        by_department.append(
            DepartmentComplianceOut(
                department_id=department.id,
                code=department.code,
                name=department.name,
                current=bucket["current"],
                due_soon=bucket["due_soon"],
                overdue=bucket["overdue"],
                unscheduled=bucket["unscheduled"],
                total=total,
            )
        )

    completion_trend = _completion_trend(
        db,
        as_of=as_of,
        department_id=department_id,
        classification_id=classification_id,
        document_type=document_type,
        q=needle or None,
        department_scope=department_scope,
    )

    return ComplianceDashboardOut(
        as_of=as_of,
        due_soon_days=DUE_SOON_DAYS,
        kpis=kpis,
        compliance=compliance,
        upcoming_by_month=upcoming_by_month,
        by_department=by_department,
        completion_trend=completion_trend,
        items=items,
    )


def _completion_trend(
    db: Session,
    *,
    as_of: dt.date,
    department_id: int | None,
    classification_id: int | None,
    document_type: str | None,
    q: str | None,
    department_scope: DepartmentScope = "all",
) -> list[MonthCountOut]:
    """Completed review cycles by site month — from ``document_reviews.completed_at`` only."""
    from app.documents.department_scope import apply_department_scope

    start_year, start_month = _add_months(as_of.year, as_of.month, -11)
    range_start = dt.datetime(start_year, start_month, 1, tzinfo=SITE_TIME_ZONE).astimezone(dt.UTC)
    next_year, next_month = _add_months(as_of.year, as_of.month, 1)
    range_end = dt.datetime(next_year, next_month, 1, tzinfo=SITE_TIME_ZONE).astimezone(dt.UTC)

    statement = (
        select(DocumentReview.completed_at)
        .join(ControlledDocument, ControlledDocument.id == DocumentReview.document_id)
        .join(Department, Department.id == ControlledDocument.department_id)
        .where(
            DocumentReview.status == "completed",
            DocumentReview.completed_at.is_not(None),
            DocumentReview.completed_at >= range_start,
            DocumentReview.completed_at < range_end,
        )
    )
    statement = apply_department_scope(
        statement, department_scope=department_scope, department_code_column=Department.code
    )
    if department_id is not None:
        statement = statement.where(ControlledDocument.department_id == department_id)
    if classification_id is not None:
        statement = statement.where(ControlledDocument.classification_id == classification_id)
    if document_type:
        statement = statement.where(ControlledDocument.document_type == document_type)
    if q:
        pattern = f"%{q}%"
        statement = statement.where(
            ControlledDocument.document_number.ilike(pattern)
            | ControlledDocument.title.ilike(pattern)
        )

    buckets: dict[tuple[int, int], int] = defaultdict(int)
    for completed_at in db.scalars(statement):
        if completed_at is None:
            continue
        site_date = _site_date(completed_at)
        buckets[(site_date.year, site_date.month)] += 1

    trend: list[MonthCountOut] = []
    for offset in range(12):
        year, month = _add_months(start_year, start_month, offset)
        trend.append(
            MonthCountOut(
                year=year,
                month=month,
                label=_month_label(year, month),
                count=buckets.get((year, month), 0),
            )
        )
    return trend
