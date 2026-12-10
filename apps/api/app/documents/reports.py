"""Document Control management reports for the shared export catalog (DOCCTRL-060)."""

from __future__ import annotations

import datetime as dt
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth import people
from app.core.permissions import Permission
from app.documents.models import ControlledDocument, Department, DocumentReview
from app.documents.reference import (
    DOCUMENT_TYPES,
    DUE_SOON_DAYS,
    REVIEW_COMPLIANCE_LABELS,
    REVIEW_OUTCOMES,
)
from app.documents.register_service import review_compliance
from app.documents.review_schedule import format_frequency_label
from app.reports.definitions import ReportContent, ReportContext, ReportDefinition
from app.reports.model import Column, Kpi, Table

MODULE = "Document Control"
_FORMULA_PREFIX = re.compile(r"^[=+\-@]")


class DocumentReportFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    department_id: int | None = Field(default=None, alias="departmentId")
    document_type: str | None = Field(default=None, alias="documentType")
    classification_id: int | None = Field(default=None, alias="classificationId")
    review_status: Literal["all", "current", "due_soon", "overdue", "unscheduled"] = Field(
        default="all", alias="reviewStatus"
    )
    status: Literal["active", "archived", "all"] = "active"
    from_date: dt.date | None = Field(default=None, alias="from")
    to_date: dt.date | None = Field(default=None, alias="to")


def _safe_text(value: str | None) -> str:
    text = value or ""
    if _FORMULA_PREFIX.match(text):
        return f"'{text}"
    return text


def _filter_labels(filters: DocumentReportFilters, db: Session) -> list[tuple[str, str]]:
    labels: list[tuple[str, str]] = []
    if filters.department_id is not None:
        department = db.get(Department, filters.department_id)
        labels.append(("Department", department.name if department else str(filters.department_id)))
    if filters.classification_id is not None:
        from app.documents.models import DocumentClassification

        classification = db.get(DocumentClassification, filters.classification_id)
        labels.append(
            (
                "Classification",
                classification.name if classification else str(filters.classification_id),
            )
        )
    if filters.document_type:
        labels.append(
            (
                "Document type",
                DOCUMENT_TYPES.get(filters.document_type, filters.document_type),
            )
        )
    if filters.review_status != "all":
        labels.append(
            (
                "Review status",
                REVIEW_COMPLIANCE_LABELS.get(filters.review_status, filters.review_status),
            )
        )
    if filters.status != "active":
        labels.append(("Status", filters.status.title()))
    if filters.from_date or filters.to_date:
        labels.append(
            (
                "Date range",
                f"{filters.from_date or '…'} → {filters.to_date or '…'}",
            )
        )
    return labels


def _active_documents(ctx: ReportContext) -> list[ControlledDocument]:
    filters: DocumentReportFilters = ctx.filters  # type: ignore[assignment]
    statement = (
        select(ControlledDocument)
        .options(
            joinedload(ControlledDocument.department),
            joinedload(ControlledDocument.classification),
        )
        .join(Department)
        .order_by(ControlledDocument.document_number, ControlledDocument.id)
    )
    if filters.status == "active":
        statement = statement.where(ControlledDocument.status == "active")
    elif filters.status == "archived":
        statement = statement.where(ControlledDocument.status == "archived")
    if filters.department_id is not None:
        statement = statement.where(ControlledDocument.department_id == filters.department_id)
    if filters.document_type:
        statement = statement.where(ControlledDocument.document_type == filters.document_type)
    if filters.classification_id is not None:
        statement = statement.where(
            ControlledDocument.classification_id == filters.classification_id
        )
    rows = list(ctx.session.scalars(statement).unique())
    if filters.review_status != "all":
        rows = [
            row
            for row in rows
            if review_compliance(row.due_next, today=ctx.today) == filters.review_status
        ]
    return rows


REGISTER_COLUMNS = [
    Column("Document Number", "text", 18),
    Column("Title", "text", 36),
    Column("Type", "text", 16),
    Column("Classification", "text", 14),
    Column("Department", "text", 18),
    Column("Revision", "text", 10),
    Column("Effective Date", "date", 12),
    Column("Frequency", "text", 14),
    Column("Owner", "text", 18),
    Column("Status", "text", 12),
    Column("Due Next", "date", 12),
    Column("Last Completed", "date", 14),
    Column("Compliance", "text", 12),
    Column("SharePoint URL", "text", 40),
    Column("Notes", "text", 36),
]


def build_register(ctx: ReportContext) -> ReportContent:
    filters: DocumentReportFilters = ctx.filters  # type: ignore[assignment]
    rows_out: list[list] = []
    for document in _active_documents(ctx):
        compliance = review_compliance(document.due_next, today=ctx.today)
        unit = document.review_frequency_unit or "days"
        rows_out.append(
            [
                _safe_text(document.document_number),
                _safe_text(document.title),
                DOCUMENT_TYPES.get(document.document_type, document.document_type),
                document.classification.name if document.classification else None,
                document.department.name,
                _safe_text(document.revision),
                document.revision_effective_date,
                format_frequency_label(document.review_frequency_days, unit),
                _safe_text(document.document_owner),
                document.status,
                document.due_next,
                document.last_completed_on,
                REVIEW_COMPLIANCE_LABELS[compliance],
                _safe_text(document.sharepoint_url),
                _safe_text(document.notes),
            ]
        )
    return ReportContent(
        filters=_filter_labels(filters, ctx.session),
        kpis=[Kpi("Documents", len(rows_out))],
        tables=[
            Table(
                title="Master Document Register",
                columns=REGISTER_COLUMNS,
                rows=rows_out,
                sheet="Register",
                pdf_columns=[0, 1, 3, 4, 10, 12],
                pdf_row_limit=40,
            )
        ],
        notes=["Archived documents are included only when Status = archived or all."],
        filename_period=ctx.period.filename_part,
    )


def build_overdue(ctx: ReportContext) -> ReportContent:
    filters = DocumentReportFilters.model_validate(
        {**ctx.filters.model_dump(by_alias=True), "reviewStatus": "overdue", "status": "active"}
    )
    scoped = ReportContext(
        session=ctx.session,
        principal=ctx.principal,
        period=ctx.period,
        filters=filters,
        today=ctx.today,
        now=ctx.now,
    )
    content = build_register(scoped)
    return ReportContent(
        filters=content.filters,
        kpis=[Kpi("Overdue documents", content.kpis[0].value)],
        tables=[
            Table(
                title="Overdue Reviews",
                columns=REGISTER_COLUMNS,
                rows=content.tables[0].rows,
                sheet="Overdue",
                pdf_columns=[0, 1, 3, 4, 10, 12],
                pdf_row_limit=40,
            )
        ],
        subtitle="Active documents past their next review due date.",
        filename_period=ctx.period.filename_part,
    )


def build_upcoming(ctx: ReportContext) -> ReportContent:
    filters = DocumentReportFilters.model_validate(
        {**ctx.filters.model_dump(by_alias=True), "reviewStatus": "due_soon", "status": "active"}
    )
    scoped = ReportContext(
        session=ctx.session,
        principal=ctx.principal,
        period=ctx.period,
        filters=filters,
        today=ctx.today,
        now=ctx.now,
    )
    content = build_register(scoped)
    return ReportContent(
        filters=[*content.filters, ("Window", f"{DUE_SOON_DAYS} days")],
        kpis=[Kpi("Due within 30 days", content.kpis[0].value)],
        tables=[
            Table(
                title="Upcoming Reviews",
                columns=REGISTER_COLUMNS,
                rows=content.tables[0].rows,
                sheet="Upcoming",
                pdf_columns=[0, 1, 3, 4, 10, 12],
                pdf_row_limit=40,
            )
        ],
        subtitle=f"Active documents due within {DUE_SOON_DAYS} days.",
        filename_period=ctx.period.filename_part,
    )


def build_department_compliance(ctx: ReportContext) -> ReportContent:
    filters: DocumentReportFilters = ctx.filters  # type: ignore[assignment]
    documents = _active_documents(ctx)
    departments = list(
        ctx.session.scalars(select(Department).order_by(Department.display_order, Department.code))
    )
    buckets: dict[int, dict[str, int]] = {
        department.id: {
            "current": 0,
            "due_soon": 0,
            "overdue": 0,
            "unscheduled": 0,
        }
        for department in departments
    }
    for document in documents:
        code = review_compliance(document.due_next, today=ctx.today)
        buckets.setdefault(
            document.department_id,
            {"current": 0, "due_soon": 0, "overdue": 0, "unscheduled": 0},
        )
        buckets[document.department_id][code] += 1
    rows = []
    for department in departments:
        counts = buckets.get(
            department.id, {"current": 0, "due_soon": 0, "overdue": 0, "unscheduled": 0}
        )
        total = sum(counts.values())
        rows.append(
            [
                department.code,
                department.name,
                counts["current"],
                counts["due_soon"],
                counts["overdue"],
                counts["unscheduled"],
                total,
            ]
        )
    total_docs = sum(row[-1] for row in rows if isinstance(row[-1], int))
    return ReportContent(
        filters=_filter_labels(filters, ctx.session),
        kpis=[
            Kpi("Active documents", total_docs),
            Kpi("Departments", len(departments)),
        ],
        tables=[
            Table(
                title="Compliance by Department",
                columns=[
                    Column("Code", "text", 8),
                    Column("Department", "text", 24),
                    Column("Current", "int", 10),
                    Column("Due Soon", "int", 10),
                    Column("Overdue", "int", 10),
                    Column("Unscheduled", "int", 12),
                    Column("Total", "int", 10),
                ],
                rows=rows,
                sheet="By Department",
            )
        ],
        notes=["Department totals reconcile to the filtered active document count."],
        filename_period=ctx.period.filename_part,
    )


def build_completed_history(ctx: ReportContext) -> ReportContent:
    filters: DocumentReportFilters = ctx.filters  # type: ignore[assignment]
    statement = (
        select(DocumentReview)
        .join(DocumentReview.document)
        .options(
            joinedload(DocumentReview.document).joinedload(ControlledDocument.department),
            joinedload(DocumentReview.actions),
        )
        .where(DocumentReview.status == "completed")
        .order_by(DocumentReview.completed_at.desc(), DocumentReview.id.desc())
    )
    if filters.department_id is not None:
        statement = statement.where(ControlledDocument.department_id == filters.department_id)
    if filters.document_type:
        statement = statement.where(ControlledDocument.document_type == filters.document_type)
    reviews = list(ctx.session.scalars(statement).unique())
    if filters.from_date or filters.to_date:
        filtered = []
        for review in reviews:
            completed = review.completed_at
            if completed is None:
                continue
            day = completed.date()
            if filters.from_date and day < filters.from_date:
                continue
            if filters.to_date and day > filters.to_date:
                continue
            filtered.append(review)
        reviews = filtered

    actor_ids = {
        value
        for review in reviews
        for value in (
            review.assigned_reviewer_user_id,
            review.signed_off_by,
            review.secondary_approver,
        )
        if value
    }
    names = people.display_names(ctx.session, actor_ids)
    rows = []
    for review in reviews:
        document = review.document
        rows.append(
            [
                _safe_text(document.document_number),
                _safe_text(document.title),
                document.department.name,
                DOCUMENT_TYPES.get(document.document_type, document.document_type),
                review.due_date,
                review.completed_at,
                REVIEW_OUTCOMES.get(review.outcome or "", review.outcome),
                _safe_text(review.revision_at_sign_off),
                people.actor_label(review.assigned_reviewer_user_id, names),
                people.actor_label(review.signed_off_by, names) if review.signed_off_by else None,
                people.actor_label(review.secondary_approver, names)
                if review.secondary_approver
                else None,
            ]
        )
    return ReportContent(
        filters=_filter_labels(filters, ctx.session),
        kpis=[Kpi("Completed reviews", len(rows))],
        tables=[
            Table(
                title="Completed Review History",
                columns=[
                    Column("Document Number", "text", 16),
                    Column("Title", "text", 28),
                    Column("Department", "text", 16),
                    Column("Type", "text", 14),
                    Column("Review Due", "date", 12),
                    Column("Completed At", "datetime", 16),
                    Column("Outcome", "text", 16),
                    Column("Revision at Sign-Off", "text", 14),
                    Column("Reviewer", "text", 16),
                    Column("Signed Off By", "text", 16),
                    Column("Secondary Approver", "text", 16),
                ],
                rows=rows,
                sheet="Completed Reviews",
                pdf_columns=[0, 2, 5, 6, 7, 8],
                pdf_row_limit=40,
            )
        ],
        notes=[
            "Revision at sign-off comes from the immutable review record, "
            "not the live register revision."
        ],
        filename_period=ctx.period.filename_part,
    )


REGISTER = ReportDefinition(
    key="document-register",
    title="Master Document Register",
    module=MODULE,
    filename="Document-Register",
    view_permissions=(Permission.DOCUMENT_CONTROL_VIEW,),
    export_permission=Permission.DOCUMENT_CONTROL_EXPORT,
    filters=DocumentReportFilters,
    build=build_register,
    period_modes=frozenset({"all"}),
)

OVERDUE = ReportDefinition(
    key="document-overdue-reviews",
    title="Overdue Reviews",
    module=MODULE,
    filename="Document-Overdue-Reviews",
    view_permissions=(Permission.DOCUMENT_CONTROL_VIEW,),
    export_permission=Permission.DOCUMENT_CONTROL_EXPORT,
    filters=DocumentReportFilters,
    build=build_overdue,
    period_modes=frozenset({"all"}),
)

UPCOMING = ReportDefinition(
    key="document-upcoming-reviews",
    title="Upcoming Reviews",
    module=MODULE,
    filename="Document-Upcoming-Reviews",
    view_permissions=(Permission.DOCUMENT_CONTROL_VIEW,),
    export_permission=Permission.DOCUMENT_CONTROL_EXPORT,
    filters=DocumentReportFilters,
    build=build_upcoming,
    period_modes=frozenset({"all"}),
)

DEPARTMENT = ReportDefinition(
    key="document-department-compliance",
    title="Department Compliance",
    module=MODULE,
    filename="Document-Department-Compliance",
    view_permissions=(Permission.DOCUMENT_CONTROL_VIEW,),
    export_permission=Permission.DOCUMENT_CONTROL_EXPORT,
    filters=DocumentReportFilters,
    build=build_department_compliance,
    period_modes=frozenset({"all"}),
)

COMPLETED = ReportDefinition(
    key="document-completed-reviews",
    title="Completed Review History",
    module=MODULE,
    filename="Document-Completed-Reviews",
    view_permissions=(Permission.DOCUMENT_CONTROL_VIEW,),
    export_permission=Permission.DOCUMENT_CONTROL_EXPORT,
    filters=DocumentReportFilters,
    build=build_completed_history,
    period_modes=frozenset({"all", "ytd", "month"}),
)
