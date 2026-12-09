"""Seed an isolated DEV Document Control dataset from Jennifer's workbook.

Safety
------
Writes only to ``operations_platform_dev`` (or the shared test DB). Refuses
production environment and any other database name. Never modifies the source
workbook.

Usage (from apps/api, with DATABASE_URL pointing at operations_platform_dev)::

    .\\.venv\\Scripts\\python.exe scripts\\seed_docctrl_dev_dataset.py
    .\\.venv\\Scripts\\python.exe scripts\\seed_docctrl_dev_dataset.py --validate-only

Idempotent: workbook rows are keyed by ``source_id``; synthetic reviews are
keyed by marker notes. Re-running skips existing records.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

from openpyxl import load_workbook
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.auth.models import User, UserRole
from app.documents import dashboard_service, register_service, review_service
from app.documents.models import (
    ControlledDocument,
    Department,
    DocumentClassification,
    DocumentReview,
)
from app.documents.reference import DOCUMENT_PREFIX_MAP, DOCUMENT_TYPES
from app.documents.register_service import (
    normalize_document_number_key,
    normalize_title_key,
)
from app.documents.schemas import (
    ControlledDocumentCreate,
    DocumentReviewActionCreate,
    DocumentReviewCreate,
    DocumentReviewFeedbackUpdate,
    DocumentReviewSignOff,
    DocumentReviewVersioned,
)
from app.documents.service import Actor
from app.safety.site_calendar import site_today

ROOT = Path(__file__).resolve().parents[3]
WORKBOOK = ROOT / "docs" / "QMS-001-1 Master Document List.xlsx"
SEED_VERSION = "v1"
SOURCE = "spreadsheet"
ALLOWED_DATABASE_NAMES = frozenset({"operations_platform_dev", "operations_platform_test"})
FORBIDDEN_ENVIRONMENTS = frozenset({"production", "prod"})

REVIEWER_ID = uuid.UUID("00000000-0000-4000-8000-d0c7e1000001")
APPROVER_ID = uuid.UUID("00000000-0000-4000-8000-d0c7e1000002")
REVIEWER_EMAIL = "dev-docctrl-reviewer@example.local"
APPROVER_EMAIL = "dev-docctrl-approver@example.local"

# Workbook document numbers chosen for department / classification / frequency coverage.
# Dates and owners come from the workbook; SharePoint URLs are left unset.
WORKBOOK_SELECTION: tuple[str, ...] = (
    "CSR-001",
    "EMS-001",
    "MANT-001",
    "LAB-001",
    "LAB-002",
    "QMS-001",
    "QMS-001-1",
    "RMS-001",
    "RMS-002",
    "SMS-001",
    "SMS-002",
    "WHS-001",
    "PSM-001",
    "N/A|Integrated Health, Safety, Environmental, and Quality Policy",
    "N/A|LCY Accountability Log",
)

# Biannual is ambiguous in the workbook; seed uses twice-per-year (6 months).
# Next-review dates from the workbook are preserved unchanged.
BIANNUAL_DAYS = 6
BIANNUAL_UNIT = "months"

REVIEW_MARKERS = {
    "completed_no_change": "[DEV-SEED-REVIEW:completed-no-change]",
    "changes_required": "[DEV-SEED-REVIEW:changes-required]",
    "awaiting_approval": "[DEV-SEED-REVIEW:awaiting-approval]",
}


@dataclass(frozen=True)
class WorkbookRow:
    workbook_department: str
    document_number: str
    revision: str
    document_type_label: str
    title: str
    owner: str
    effective: dt.date | None
    frequency_label: str
    due_next: dt.date | None
    status_label: str


def _die(message: str, code: int = 2) -> None:
    print(f"REFUSED: {message}", file=sys.stderr)
    raise SystemExit(code)


def _load_process_database_url() -> tuple[str, str, str]:
    """Use the process environment only — do not fall back to .env production-shaped URLs."""
    url = os.environ.get("DATABASE_URL", "").strip()
    environment = (os.environ.get("ENVIRONMENT") or "development").strip().lower()
    if not url:
        _die(
            "DATABASE_URL is not set in the process environment. "
            "Point it at operations_platform_dev before seeding."
        )
    if environment in FORBIDDEN_ENVIRONMENTS:
        _die(f"ENVIRONMENT={environment} is not allowed for this seed.")
    parsed = urlparse(url)
    db_name = unquote((parsed.path or "").lstrip("/")).split("?")[0]
    host = (parsed.hostname or "").lower()
    if db_name not in ALLOWED_DATABASE_NAMES:
        _die(
            f"database '{db_name}' is not an approved isolated DEV target. "
            f"Allowed: {', '.join(sorted(ALLOWED_DATABASE_NAMES))}."
        )
    return url, db_name, host


def _parse_date(value: object) -> dt.date | None:
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    _die(f"unparseable workbook date: {value!r}")


def _parse_frequency(label: str) -> tuple[int, str]:
    key = re.sub(r"\s+", " ", label.strip().casefold())
    if key in {"annually", "annual", "yearly"}:
        return 1, "years"
    if key in {"biannually", "bi-annually", "bi annually", "semiannually", "semi-annually"}:
        return BIANNUAL_DAYS, BIANNUAL_UNIT
    match = re.fullmatch(r"(\d+)\s+years?", key)
    if match:
        return int(match.group(1)), "years"
    match = re.fullmatch(r"(\d+)\s+months?", key)
    if match:
        return int(match.group(1)), "months"
    _die(f"unrecognized workbook frequency: {label!r}")


def _parse_status(label: str) -> str:
    key = label.strip().casefold()
    if key in {"active"}:
        return "active"
    if key in {"not active", "inactive"}:
        return "inactive"
    if key in {"draft"}:
        return "draft"
    if key in {"archived"}:
        return "archived"
    _die(f"unrecognized workbook document status: {label!r}")


def _parse_document_type(label: str) -> str:
    folded = label.strip().casefold()
    for code, name in DOCUMENT_TYPES.items():
        if folded in {code.casefold(), name.casefold()}:
            return code
    _die(f"unsupported workbook document type: {label!r}")


def _prefix(document_number: str) -> str | None:
    if document_number.casefold() == "n/a":
        return None
    match = re.match(r"^([A-Za-z]+)", document_number.strip())
    return match.group(1).upper() if match else None


def _workbook_source_id(row: WorkbookRow, department_code: str, document_type: str) -> str:
    number_key = normalize_document_number_key(row.document_number)
    if number_key == "n/a":
        title_key = normalize_title_key(row.title)
        return (
            f"dev-docctrl-seed:workbook:{SEED_VERSION}:{department_code}:"
            f"{document_type}:{number_key}:{title_key}"
        )
    return (
        f"dev-docctrl-seed:workbook:{SEED_VERSION}:{department_code}:{document_type}:{number_key}"
    )


def _synthetic_source_id(code: str) -> str:
    return f"dev-docctrl-seed:synthetic:{SEED_VERSION}:{code}"


def _read_workbook_rows() -> dict[str, WorkbookRow]:
    if not WORKBOOK.is_file():
        _die(f"workbook not found: {WORKBOOK}")
    workbook = load_workbook(WORKBOOK, data_only=True, read_only=True)
    sheet = workbook[workbook.sheetnames[0]]
    matrix = list(sheet.iter_rows(values_only=True))
    headers = [str(cell).strip().casefold() if cell is not None else "" for cell in matrix[1]]
    index = {header: position for position, header in enumerate(headers) if header}
    required = (
        "department",
        "document number",
        "revision number",
        "document type",
        "document name",
        "owner",
        "effective date",
        "frequency",
        "next review date",
        "document status",
    )
    missing = [name for name in required if name not in index]
    if missing:
        _die(f"workbook missing columns: {', '.join(missing)}")

    carried_department: str | None = None
    by_key: dict[str, WorkbookRow] = {}
    for raw in matrix[2:]:
        if all(cell is None or str(cell).strip() == "" for cell in raw):
            continue
        department_value = raw[index["department"]]
        if department_value is not None and str(department_value).strip():
            carried_department = str(department_value).strip()
        number = raw[index["document number"]]
        title = raw[index["document name"]]
        if number is None or title is None or carried_department is None:
            continue
        number_text = str(number).strip()
        title_text = str(title).strip()
        owner = raw[index["owner"]]
        if owner is None or not str(owner).strip():
            _die(f"workbook row {number_text!r} is missing an owner; refusing to invent one.")
        row = WorkbookRow(
            workbook_department=carried_department,
            document_number=number_text,
            revision=str(raw[index["revision number"]]).strip(),
            document_type_label=str(raw[index["document type"]]).strip(),
            title=title_text,
            owner=str(owner).strip(),
            effective=_parse_date(raw[index["effective date"]]),
            frequency_label=str(raw[index["frequency"]]).strip(),
            due_next=_parse_date(raw[index["next review date"]]),
            status_label=str(raw[index["document status"]]).strip(),
        )
        key = f"N/A|{title_text}" if number_text.casefold() == "n/a" else number_text
        by_key[key] = row
    return by_key


def _department_by_code(db: Session, code: str) -> Department:
    row = db.scalar(select(Department).where(Department.code == code))
    if row is None or not row.active:
        _die(f"department {code} is missing or inactive in the target database.")
    return row


def _classification_by_code(db: Session, code: str) -> DocumentClassification:
    row = db.scalar(select(DocumentClassification).where(DocumentClassification.code == code))
    if row is None or not row.active:
        _die(f"classification {code} is missing or inactive in the target database.")
    return row


def _ensure_user(
    db: Session,
    *,
    user_id: uuid.UUID,
    email: str,
    name: str,
    role_code: str,
    now: dt.datetime,
) -> User:
    user = db.get(User, user_id)
    if user is None:
        user = User(
            id=user_id,
            email=email,
            name=name,
            status="active",
            password_hash=None,
            created_at=now,
            created_by="dev-docctrl-seed",
            updated_at=now,
            updated_by="dev-docctrl-seed",
        )
        db.add(user)
        db.flush()
        print(f"created user {email}")
    else:
        user.status = "active"
        user.name = name
        user.updated_at = now
        user.updated_by = "dev-docctrl-seed"
        print(f"reused user {email}")

    existing = db.scalar(
        select(UserRole.user_id).where(UserRole.user_id == user_id, UserRole.role_code == role_code)
    )
    if existing is None:
        db.add(
            UserRole(
                user_id=user_id,
                role_code=role_code,
                assigned_at=now,
                assigned_by="dev-docctrl-seed",
            )
        )
        db.flush()
    return user


def _find_by_source_id(db: Session, source_id: str) -> ControlledDocument | None:
    return db.scalar(select(ControlledDocument).where(ControlledDocument.source_id == source_id))


def _mapping_for_row(row: WorkbookRow) -> tuple[str, str]:
    prefix = _prefix(row.document_number)
    if prefix is None:
        # Approved nonstandard N/A → GEN; owning department from workbook group.
        group = row.workbook_department.casefold()
        if "lab" in group:
            return "GEN", "LAB"
        if "safety" in group:
            return "GEN", "SAFE"
        _die(f"no department mapping for nonstandard row in {row.workbook_department!r}")
    if prefix not in DOCUMENT_PREFIX_MAP:
        _die(f"document prefix {prefix} is not in the approved mapping.")
    classification_code, department_code = DOCUMENT_PREFIX_MAP[prefix]
    return classification_code, department_code


def _seed_workbook_documents(db: Session, actor: Actor) -> dict[str, ControlledDocument]:
    workbook_rows = _read_workbook_rows()
    created: dict[str, ControlledDocument] = {}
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
        source_id = _workbook_source_id(row, department_code, document_type)
        existing = _find_by_source_id(db, source_id)
        if existing is not None:
            print(f"skip workbook {row.document_number} ({source_id})")
            created[key] = existing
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
        created[key] = loaded
        print(
            f"created workbook {row.document_number} → {department_code}/{classification_code} "
            f"due={row.due_next} freq={frequency_days} {frequency_unit}"
        )
    return created


def _seed_synthetic_document(
    db: Session,
    actor: Actor,
    *,
    code: str,
    title: str,
    department_code: str,
    classification_code: str,
    requires_secondary_approval: bool,
    due_next: dt.date,
) -> ControlledDocument:
    source_id = _synthetic_source_id(code)
    existing = _find_by_source_id(db, source_id)
    if existing is not None:
        print(f"skip synthetic {code}")
        return existing
    department = _department_by_code(db, department_code)
    classification = _classification_by_code(db, classification_code)
    out = register_service.create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=f"DEV-SEED-{code.upper()}",
            title=title,
            department_id=department.id,
            document_type="sop",
            classification_id=classification.id,
            revision="DEV",
            revision_effective_date=due_next - dt.timedelta(days=365),
            review_frequency_days=1,
            review_frequency_unit="years",
            due_next=due_next,
            document_owner="DEV Seed Owner",
            sharepoint_url=None,
            status="active",
            source=SOURCE,
            source_id=source_id,
            requires_secondary_approval=requires_secondary_approval,
        ),
        actor,
    )
    db.flush()
    loaded = db.get(ControlledDocument, out.id)
    if loaded is None:
        _die(f"failed to reload synthetic document {code}")
    print(f"created synthetic {code} id={loaded.id}")
    return loaded


def _review_has_marker(db: Session, document_id: int, marker: str) -> bool:
    reviews = list(
        db.scalars(select(DocumentReview).where(DocumentReview.document_id == document_id))
    )
    for review in reviews:
        blob = " ".join(
            part
            for part in (
                review.general_findings,
                review.reviewer_notes,
                review.additional_notes,
            )
            if part
        )
        if marker in blob:
            return True
    return False


def _seed_reviews(
    db: Session,
    *,
    reviewer: Actor,
    approver: Actor,
    today: dt.date,
) -> None:
    completed_doc = _seed_synthetic_document(
        db,
        reviewer,
        code="completed-no-change",
        title="[DEV SYNTHETIC] Completed review with no changes",
        department_code="QUAL",
        classification_code="QMS",
        requires_secondary_approval=False,
        due_next=today + dt.timedelta(days=45),
    )
    changes_doc = _seed_synthetic_document(
        db,
        reviewer,
        code="changes-required",
        title="[DEV SYNTHETIC] Review with required changes",
        department_code="ENV",
        classification_code="EMS",
        requires_secondary_approval=False,
        due_next=today + dt.timedelta(days=20),
    )
    awaiting_doc = _seed_synthetic_document(
        db,
        reviewer,
        code="awaiting-approval",
        title="[DEV SYNTHETIC] Review awaiting secondary approval",
        department_code="SAFE",
        classification_code="SMS",
        requires_secondary_approval=True,
        due_next=today - dt.timedelta(days=3),
    )

    marker = REVIEW_MARKERS["completed_no_change"]
    if _review_has_marker(db, completed_doc.id, marker):
        print("skip review completed-no-change")
    else:
        review = review_service.create_review(
            db,
            completed_doc.id,
            DocumentReviewCreate(
                assigned_reviewer_user_id=str(REVIEWER_ID),
                due_date=completed_doc.due_next,
            ),
            reviewer,
        )
        db.flush()
        started = review_service.start_review(
            db, review.id, DocumentReviewVersioned(version=review.version), reviewer
        )
        db.flush()
        noted = review_service.update_feedback(
            db,
            review.id,
            DocumentReviewFeedbackUpdate(
                version=started.version,
                general_findings=f"{marker} DEV seed completed review (no changes).",
                reviewer_notes="Seeded through normal workflow for DEV validation.",
            ),
            reviewer,
        )
        db.flush()
        ready = review_service.prepare_signoff(
            db, review.id, DocumentReviewVersioned(version=noted.version), reviewer
        )
        db.flush()
        done = review_service.sign_off(
            db,
            review.id,
            DocumentReviewSignOff(
                version=ready.version,
                revision=completed_doc.revision,
                revision_acknowledged=True,
            ),
            reviewer,
        )
        db.flush()
        print(f"created review completed-no-change status={done.status} outcome={done.outcome}")

    marker = REVIEW_MARKERS["changes_required"]
    if _review_has_marker(db, changes_doc.id, marker):
        print("skip review changes-required")
    else:
        review = review_service.create_review(
            db,
            changes_doc.id,
            DocumentReviewCreate(
                assigned_reviewer_user_id=str(REVIEWER_ID),
                due_date=changes_doc.due_next,
            ),
            reviewer,
        )
        db.flush()
        started = review_service.start_review(
            db, review.id, DocumentReviewVersioned(version=review.version), reviewer
        )
        db.flush()
        noted = review_service.update_feedback(
            db,
            review.id,
            DocumentReviewFeedbackUpdate(
                version=started.version,
                general_findings=f"{marker} DEV seed review stopped in changes_required.",
            ),
            reviewer,
        )
        db.flush()
        with_action = review_service.add_action(
            db,
            review.id,
            DocumentReviewActionCreate(
                version=noted.version,
                description="[DEV] Clarify PPE language",
                existing_wording="Wear gloves",
                proposed_change="Wear gloves and safety glasses",
                reason_for_change="DEV seed required-change example",
            ),
            reviewer,
        )
        db.flush()
        print(
            f"created review changes-required status={with_action.status} "
            f"open_actions={with_action.open_action_count}"
        )

    marker = REVIEW_MARKERS["awaiting_approval"]
    if _review_has_marker(db, awaiting_doc.id, marker):
        print("skip review awaiting-approval")
    else:
        review = review_service.create_review(
            db,
            awaiting_doc.id,
            DocumentReviewCreate(
                assigned_reviewer_user_id=str(REVIEWER_ID),
                due_date=awaiting_doc.due_next,
            ),
            reviewer,
        )
        db.flush()
        started = review_service.start_review(
            db, review.id, DocumentReviewVersioned(version=review.version), reviewer
        )
        db.flush()
        noted = review_service.update_feedback(
            db,
            review.id,
            DocumentReviewFeedbackUpdate(
                version=started.version,
                general_findings=f"{marker} DEV seed review awaiting secondary approval.",
            ),
            reviewer,
        )
        db.flush()
        ready = review_service.prepare_signoff(
            db, review.id, DocumentReviewVersioned(version=noted.version), reviewer
        )
        db.flush()
        pending = review_service.sign_off(
            db,
            review.id,
            DocumentReviewSignOff(
                version=ready.version,
                revision=awaiting_doc.revision,
                revision_acknowledged=True,
            ),
            reviewer,
        )
        db.flush()
        if pending.status != "pending_approval":
            _die(f"expected pending_approval, got {pending.status}")
        # Approver identity is created for future UI testing; leave cycle awaiting.
        _ = approver
        print(f"created review awaiting-approval status={pending.status}")


def _validate(db: Session, today: dt.date) -> None:
    workbook_docs = list(
        db.scalars(
            select(ControlledDocument).where(
                ControlledDocument.source_id.like(f"dev-docctrl-seed:workbook:{SEED_VERSION}:%")
            )
        )
    )
    synthetic_docs = list(
        db.scalars(
            select(ControlledDocument).where(
                ControlledDocument.source_id.like(f"dev-docctrl-seed:synthetic:{SEED_VERSION}:%")
            )
        )
    )
    print(f"validate workbook_docs={len(workbook_docs)} synthetic_docs={len(synthetic_docs)}")
    if len(workbook_docs) != 15:
        _die(f"expected 15 workbook seed documents, found {len(workbook_docs)}", code=1)

    dashboard = dashboard_service.build_compliance_dashboard(db, today=today)
    active_seed = [row for row in workbook_docs + synthetic_docs if row.status == "active"]
    print(
        "validate dashboard "
        f"total_active={dashboard.kpis.total_active} "
        f"overdue={dashboard.kpis.overdue} "
        f"due_soon={dashboard.kpis.due_soon} "
        f"current={dashboard.kpis.current} "
        f"unscheduled={dashboard.kpis.unscheduled} "
        f"awaiting_approval={dashboard.kpis.awaiting_approval}"
    )
    if dashboard.kpis.total_active < len(active_seed):
        _die("dashboard total_active is lower than seeded active documents", code=1)
    if sum(slice.count for slice in dashboard.compliance) != dashboard.kpis.total_active:
        _die("compliance slices do not reconcile to total_active", code=1)
    if sum(row.total for row in dashboard.by_department) != dashboard.kpis.total_active:
        _die("department chart totals do not reconcile to total_active", code=1)

    # Workbook due dates must still match source_id rows (except synthetic completed).
    for row in workbook_docs:
        original = next(
            (item for item in dashboard.items if item.document_id == row.id),
            None,
        )
        if original is None and row.status != "active":
            continue
        if original is not None and original.due_next != row.due_next:
            _die(
                f"workbook document {row.document_number} due date drifted "
                f"({original.due_next} vs {row.due_next})",
                code=1,
            )

    completed = db.scalar(
        select(DocumentReview).where(
            DocumentReview.general_findings.contains(REVIEW_MARKERS["completed_no_change"])
        )
    )
    changes = db.scalar(
        select(DocumentReview).where(
            DocumentReview.general_findings.contains(REVIEW_MARKERS["changes_required"])
        )
    )
    awaiting = db.scalar(
        select(DocumentReview).where(
            DocumentReview.general_findings.contains(REVIEW_MARKERS["awaiting_approval"])
        )
    )
    if completed is None or completed.status != "completed" or completed.outcome != "no_change":
        _die("completed-no-change review missing or incorrect", code=1)
    if changes is None or changes.status != "changes_required":
        _die("changes-required review missing or incorrect", code=1)
    if awaiting is None or awaiting.status != "pending_approval":
        _die("awaiting-approval review missing or incorrect", code=1)
    if dashboard.kpis.awaiting_approval < 1:
        _die("dashboard awaiting_approval KPI did not see the pending review", code=1)

    print("validate OK")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate the existing seed without writing.",
    )
    args = parser.parse_args(argv)

    url, db_name, host = _load_process_database_url()
    print(f"target_db={db_name} host={host} environment={os.environ.get('ENVIRONMENT')}")
    if not WORKBOOK.is_file():
        _die(f"workbook missing: {WORKBOOK}")

    engine = create_engine(url)
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    now = dt.datetime.now(dt.UTC)
    today = site_today(now)

    with maker() as db:
        # Confirm live connection name matches guard.
        live_name = db.connection().execute(text("select current_database()")).scalar()
        if live_name not in ALLOWED_DATABASE_NAMES:
            _die(f"connected database {live_name!r} is not approved.")

        if args.validate_only:
            _validate(db, today)
            return 0

        _ensure_user(
            db,
            user_id=REVIEWER_ID,
            email=REVIEWER_EMAIL,
            name="DEV DocCtrl Reviewer",
            role_code="DOCUMENT_CONTROL_ADMIN",
            now=now,
        )
        _ensure_user(
            db,
            user_id=APPROVER_ID,
            email=APPROVER_EMAIL,
            name="DEV DocCtrl Approver",
            role_code="DOCUMENT_CONTROL_ADMIN",
            now=now,
        )
        reviewer = Actor(str(REVIEWER_ID), now)
        approver = Actor(str(APPROVER_ID), now)

        _seed_workbook_documents(db, reviewer)
        _seed_reviews(db, reviewer=reviewer, approver=approver, today=today)
        db.commit()
        print("seed commit complete")
        _validate(db, today)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
