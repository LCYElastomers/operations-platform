"""DOCCTRL-TESTDATA-001: seed 15 workbook documents into operations_platform_dev.

Safety
------
Writes only to ``operations_platform_dev``. Refuses production, ``operations_platform``,
and ``operations_platform_test``. Creates Document Control register rows only —
no review history, no Safety/Quality/OperatorHub changes, no emails.

Usage (from apps/api)::

    .\\.venv\\Scripts\\python.exe scripts\\seed_docctrl_testdata_001.py
    .\\.venv\\Scripts\\python.exe scripts\\seed_docctrl_testdata_001.py --validate-only
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlparse

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.auth.roles import ADMIN_CODE
from app.core.authorization import UserPrincipal
from app.core.config import PRODUCTION_SHAPED_DATABASE_NAME, Settings, get_settings
from app.core.permissions import Permission
from app.documents import dashboard_service, register_service, review_service
from app.documents.models import (
    ControlledDocument,
    Department,
    DocumentClassification,
    DocumentReview,
)
from app.documents.reports import (
    COMPLETED,
    DEPARTMENT,
    DocumentReportFilters,
    OVERDUE,
    REGISTER,
    UPCOMING,
)
from app.documents.schemas import ControlledDocumentCreate
from app.documents.service import Actor
from app.reports.definitions import ReportContext
from app.reports.excel import render_excel
from app.reports.model import Report
from app.reports.pdf import render_pdf
from app.reports.period import resolve as resolve_period
from app.safety.site_calendar import site_today

# Reuse workbook parsing / mapping helpers from the established DEV seed module.
from scripts.seed_docctrl_dev_dataset import (  # noqa: E402
    WORKBOOK,
    WorkbookRow,
    _mapping_for_row,
    _parse_document_type,
    _parse_frequency,
    _parse_status,
    _read_workbook_rows,
)

FIXTURE_MARK = "DEV_TEST_WORKBOOK_SAMPLE"
SEED_VERSION = "v1"
SOURCE = "spreadsheet"
ALLOWED_DATABASE_NAMES = frozenset({"operations_platform_dev"})
FORBIDDEN_DATABASE_NAMES = frozenset(
    {PRODUCTION_SHAPED_DATABASE_NAME, "operations_platform_test"}
)
FORBIDDEN_ENVIRONMENTS = frozenset({"production", "prod"})
ACTOR_ID = "docctrl-testdata-001"

# Required examples + seven active rows for department / type / due-date spread.
WORKBOOK_SELECTION: tuple[str, ...] = (
    "CSR-001",
    "EMS-001",
    "MANT-IE-001",
    "LAB-001",
    "SMS-007",
    "RMS-001",
    "QMS-001",
    "WHS-001",
    # Additional seven
    "QMS-001-1",
    "QMS-002",
    "LAB-002",
    "RMS-002",
    "SMS-001",
    "PSM-001",
    "EMS-002",
)


def _die(message: str, code: int = 2) -> None:
    print(f"REFUSED: {message}", file=sys.stderr)
    raise SystemExit(code)


def _load_and_guard() -> tuple[str, str, str]:
    url = os.environ.get("DATABASE_URL", "").strip()
    environment = (os.environ.get("ENVIRONMENT") or "").strip().lower()
    if not url:
        _die("DATABASE_URL is not set in the process environment.")
    if not environment:
        _die("ENVIRONMENT is not set in the process environment.")
    if environment in FORBIDDEN_ENVIRONMENTS or environment != "development":
        _die(f"ENVIRONMENT={environment} is not allowed (need development).")

    parsed = urlparse(url)
    db_name = unquote((parsed.path or "").lstrip("/")).split("?")[0]
    host = (parsed.hostname or "").lower()
    user = unquote(parsed.username or "")
    if db_name in FORBIDDEN_DATABASE_NAMES:
        _die(f"database '{db_name}' is forbidden for this seed.")
    if db_name not in ALLOWED_DATABASE_NAMES:
        _die(f"database '{db_name}' is not operations_platform_dev.")
    if user != "operations_platform_dev_user":
        _die(f"database user '{user}' is not operations_platform_dev_user.")
    if host != "192.168.50.12":
        _die(f"host '{host}' is not the approved DEV host 192.168.50.12.")

    get_settings.cache_clear()
    settings = get_settings()
    if settings.environment != "development":
        _die(f"settings.environment={settings.environment} (need development).")
    try:
        Settings(
            _env_file=None,
            environment="development",
            database_url=(
                f"postgresql+psycopg://u:x@192.168.50.12:5432/{PRODUCTION_SHAPED_DATABASE_NAME}"
            ),
        )
        _die("production database guard is inactive.")
    except ValueError:
        print("guard_active=True")

    return url, db_name, host


def _source_id(row: WorkbookRow, department_code: str, document_type: str) -> str:
    from app.documents.register_service import (
        normalize_document_number_key,
        normalize_title_key,
    )

    number_key = normalize_document_number_key(row.document_number)
    if number_key == "n/a":
        title_key = normalize_title_key(row.title)
        return (
            f"{FIXTURE_MARK}:{SEED_VERSION}:{department_code}:{document_type}:"
            f"{number_key}:{title_key}"
        )
    return f"{FIXTURE_MARK}:{SEED_VERSION}:{department_code}:{document_type}:{number_key}"


def _find_by_source_id(db: Session, source_id: str) -> ControlledDocument | None:
    return db.scalar(select(ControlledDocument).where(ControlledDocument.source_id == source_id))


def _department_by_code(db: Session, code: str) -> Department:
    row = db.scalar(select(Department).where(Department.code == code))
    if row is None or not row.active:
        _die(f"department {code} is missing or inactive.")
    return row


def _classification_by_code(db: Session, code: str) -> DocumentClassification:
    row = db.scalar(select(DocumentClassification).where(DocumentClassification.code == code))
    if row is None or not row.active:
        _die(f"classification {code} is missing or inactive.")
    return row


def _seed(db: Session, actor: Actor) -> list[ControlledDocument]:
    workbook_rows = _read_workbook_rows()
    if len(WORKBOOK_SELECTION) != 15:
        _die(f"selection must be exactly 15 keys, found {len(WORKBOOK_SELECTION)}")
    created: list[ControlledDocument] = []
    for key in WORKBOOK_SELECTION:
        if key not in workbook_rows:
            _die(f"selected workbook key not found: {key}")
        row = workbook_rows[key]
        classification_code, department_code = _mapping_for_row(row)
        department = _department_by_code(db, department_code)
        classification = _classification_by_code(db, classification_code)
        document_type = _parse_document_type(row.document_type_label)
        frequency_days, frequency_unit = _parse_frequency(row.frequency_label)
        status = _parse_status(row.status_label)
        if status != "active":
            _die(f"selected document {key} is status={status}; need active workbook rows.")
        source_id = _source_id(row, department_code, document_type)
        if len(source_id) > 200:
            _die(f"source_id too long ({len(source_id)}): {source_id}")
        existing = _find_by_source_id(db, source_id)
        if existing is not None:
            print(
                f"skip {row.document_number} dept={department_code} "
                f"class={classification_code} source_id={source_id}"
            )
            created.append(existing)
            continue
        out = register_service.create_controlled_document(
            db,
            ControlledDocumentCreate(
                document_number=row.document_number,
                title=row.title,
                department_id=department.id,
                document_type=document_type,
                classification_id=classification.id,
                revision=row.revision,
                revision_effective_date=row.effective,
                review_frequency_days=frequency_days,
                review_frequency_unit=frequency_unit,  # type: ignore[arg-type]
                due_next=row.due_next,
                document_owner=row.owner,
                sharepoint_url=None,
                status=status,
                source=SOURCE,
                source_id=source_id,
                requires_secondary_approval=False,
            ),
            actor,
        )
        db.flush()
        loaded = db.get(ControlledDocument, out.id)
        if loaded is None:
            _die(f"failed to reload created document {row.document_number}")
        created.append(loaded)
        print(
            f"created {row.document_number} → {department_code}/{classification_code} "
            f"type={document_type} due={row.due_next} owner={row.owner!r}"
        )
    return created


def _fixture_docs(db: Session) -> list[ControlledDocument]:
    return list(
        db.scalars(
            select(ControlledDocument).where(
                ControlledDocument.source_id.like(f"{FIXTURE_MARK}:{SEED_VERSION}:%")
            )
        )
    )


def _validate(db: Session, today: dt.date) -> dict[str, object]:
    docs = _fixture_docs(db)
    print(f"validate fixture_docs={len(docs)}")
    if len(docs) != 15:
        _die(f"expected 15 fixture documents, found {len(docs)}", code=1)
    if any(row.status != "active" for row in docs):
        _die("all fixture documents must be active", code=1)

    fixture_ids = [row.id for row in docs]
    fixture_reviews = db.scalar(
        select(func.count()).where(DocumentReview.document_id.in_(fixture_ids))
    )
    print(f"validate fixture_reviews={fixture_reviews}")
    if fixture_reviews:
        _die(f"fixture documents unexpectedly have {fixture_reviews} reviews", code=1)

    dashboard = dashboard_service.build_compliance_dashboard(db, today=today)
    tracker = review_service.list_tracker(db, today=today)
    register = register_service.list_controlled_documents(db)

    print(
        "dashboard "
        f"total_active={dashboard.kpis.total_active} "
        f"current={dashboard.kpis.current} "
        f"due_soon={dashboard.kpis.due_soon} "
        f"overdue={dashboard.kpis.overdue} "
        f"unscheduled={dashboard.kpis.unscheduled} "
        f"awaiting_approval={dashboard.kpis.awaiting_approval}"
    )
    if dashboard.kpis.total_active != 15:
        _die(
            f"dashboard total_active={dashboard.kpis.total_active} expected 15",
            code=1,
        )
    if sum(slice.count for slice in dashboard.compliance) != dashboard.kpis.total_active:
        _die("compliance donut does not reconcile to total_active", code=1)
    if sum(row.total for row in dashboard.by_department) != dashboard.kpis.total_active:
        _die("department comparison does not reconcile to total_active", code=1)
    if len(dashboard.items) != 15:
        _die(f"dashboard items={len(dashboard.items)} expected 15", code=1)
    if sum(point.count for point in dashboard.upcoming_by_month) < 0:
        _die("upcoming chart invalid", code=1)
    print(
        "upcoming_by_month "
        + ", ".join(f"{p.label}:{p.count}" for p in dashboard.upcoming_by_month if p.count)
    )
    print(
        "by_department "
        + ", ".join(f"{row.code}:{row.total}" for row in dashboard.by_department if row.total)
    )
    print(
        "compliance "
        + ", ".join(f"{s.code}:{s.count}" for s in dashboard.compliance)
    )

    tracker_ids = {item.document_id for item in tracker.items}
    fixture_ids = {row.id for row in docs}
    if not fixture_ids.issubset(tracker_ids):
        missing = fixture_ids - tracker_ids
        _die(f"review tracker missing fixture document ids: {sorted(missing)}", code=1)
    print(f"tracker_items={len(tracker.items)} fixture_listed={len(fixture_ids)}")

    register_ids = {row.id for row in register.documents}
    if not fixture_ids.issubset(register_ids):
        _die("register listing missing fixture documents", code=1)

    # Register filter smoke: filter by one department that should have rows.
    dept_counts = Counter()
    for row in docs:
        dept = db.get(Department, row.department_id)
        assert dept is not None
        dept_counts[dept.code] += 1
    sample_dept_code, _ = dept_counts.most_common(1)[0]
    sample_dept = _department_by_code(db, sample_dept_code)
    filtered = register_service.list_controlled_documents(
        db, department_id=sample_dept.id
    )
    if not filtered.documents:
        _die(f"register filter by department {sample_dept_code} returned no rows", code=1)
    if any(row.department_id != sample_dept.id for row in filtered.documents):
        _die("register department filter returned foreign departments", code=1)
    print(
        f"register_filter department={sample_dept_code} "
        f"rows={len(filtered.documents)}"
    )

    # PDF / Excel management reports
    now = dt.datetime.now(dt.UTC)
    period = resolve_period("all", today)
    from uuid import UUID

    principal = UserPrincipal(
        user_id=UUID("00000000-0000-4000-8000-d0c7e1000099"),
        name="DOCCTRL-TESTDATA-001",
        email="docctrl-testdata@operations-platform.local",
        roles=(ADMIN_CODE,),
        granted=frozenset(Permission),
    )
    filters = DocumentReportFilters()
    ctx = ReportContext(
        session=db,
        principal=principal,
        period=period,
        filters=filters,
        today=today,
        now=now,
    )
    export_results: dict[str, dict[str, int]] = {}
    for definition in (REGISTER, OVERDUE, UPCOMING, DEPARTMENT, COMPLETED):
        content = definition.build(ctx)
        report = Report(
            key=definition.key,
            title=definition.title,
            module=definition.module,
            period_label=content.period_label or period.full_label,
            filename=f"{definition.filename}.bin",
            filters=content.filters,
            generated_at=now,
            generated_by="DOCCTRL-TESTDATA-001",
            kpis=content.kpis,
            charts=content.charts,
            tables=content.tables,
            notes=content.notes,
            subtitle=content.subtitle,
        )
        pdf_bytes = render_pdf(report)
        xlsx_bytes = render_excel(report)
        if not pdf_bytes.startswith(b"%PDF"):
            _die(f"{definition.key} PDF did not look like a PDF", code=1)
        if len(xlsx_bytes) < 64:
            _die(f"{definition.key} Excel export was empty", code=1)
        export_results[definition.key] = {
            "pdf_bytes": len(pdf_bytes),
            "xlsx_bytes": len(xlsx_bytes),
        }
        print(f"export {definition.key} pdf={len(pdf_bytes)} xlsx={len(xlsx_bytes)}")

    status_dist = Counter(item.review_compliance for item in dashboard.items)

    return {
        "documents": docs,
        "department_counts": dict(dept_counts),
        "review_status": dict(status_dist),
        "dashboard": dashboard,
        "exports": export_results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)

    url, db_name, host = _load_and_guard()
    print(f"target_db={db_name} host={host} environment={os.environ.get('ENVIRONMENT')}")
    if not WORKBOOK.is_file():
        _die(f"workbook missing: {WORKBOOK}")

    engine = create_engine(url)
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    now = dt.datetime.now(dt.UTC)
    today = site_today(now)

    with maker() as db:
        live = db.connection().execute(
            text("select current_user, current_database()")
        ).one()
        print(f"live user={live[0]} db={live[1]}")
        if live[1] != "operations_platform_dev" or live[0] != "operations_platform_dev_user":
            _die(f"live identity mismatch: {live}")

        if args.validate_only:
            result = _validate(db, today)
        else:
            actor = Actor(actor_id=ACTOR_ID, now=now)
            seeded = _seed(db, actor)
            db.commit()
            print(f"seed commit complete rows={len(seeded)}")
            result = _validate(db, today)

        print("SUMMARY_DOCUMENTS")
        for row in sorted(result["documents"], key=lambda r: r.document_number):  # type: ignore[arg-type]
            dept = db.get(Department, row.department_id)
            cls = (
                db.get(DocumentClassification, row.classification_id)
                if row.classification_id
                else None
            )
            print(
                f"  {row.document_number} | {row.title[:48]} | "
                f"dept={dept.code if dept else '?'} class={cls.code if cls else '?'} "
                f"type={row.document_type} due={row.due_next} owner={row.document_owner}"
            )
        print(f"SUMMARY_DEPARTMENTS {result['department_counts']}")
        print(f"SUMMARY_REVIEW_STATUS {result['review_status']}")
        print("VALIDATE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
