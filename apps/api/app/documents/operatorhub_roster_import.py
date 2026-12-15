"""OperatorHub → Document Control employee roster import (DOCCTRL-090C).

Workflow: Extract → Preview → Review Exceptions → Approve → Import.
Manual refresh only — never automatic. Source is SELECT-only OperatorHub.

Rules:
- Preserve OperatorHub UUID via ``external_source_id`` (prefixed source id).
- Employee number is the business identifier.
- MANUAL roster rows are never overwritten by number match.
- Group membership is proposed, never forced when shift/function incomplete.
- Group changes require explicit resolution confirmation.
- Historical review assignment snapshots are never mutated.
- Destination guards mirror SOP import (DEV → operations_platform_dev only).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.documents import operatorhub_import as sop_import
from app.documents.models import (
    DocumentImportApproval,
    DocumentImportRun,
    DocumentImportRunRow,
    ReviewEmployee,
    ReviewGroup,
    ReviewGroupMember,
)
from app.documents.email_util import normalize_email
from app.documents.name_util import compose_full_name, title_case_name_part
from app.documents.operatorhub_source import (
    OperatorHubEmployeeRow,
    OperatorHubSourceError,
    employee_is_active_in_source,
    extract_employees,
    map_employee_function,
    map_employee_shift,
    proposed_review_group_code,
)
from app.documents.reference import (
    MAX_EMPLOYEE_FIRST_NAME,
    MAX_EMPLOYEE_FULL_NAME,
    MAX_EMPLOYEE_LAST_NAME,
    MAX_EMPLOYEE_NUMBER,
    MAX_FUNCTIONAL_AREA,
    REVIEW_GROUP_FUNCTIONS,
    REVIEW_SHIFTS,
)
from app.documents.roster_service import (
    RosterRuleError,
    add_group_member,
    remove_group_member,
)
from app.documents.schemas import (
    ImportApprovalOut,
    ImportApprovalSummaryOut,
    ImportRunDetailOut,
    ImportRunListOut,
    ImportRunOut,
    ImportRunRowOut,
    ImportWarningOut,
    OperatorHubRosterPreviewOut,
    OperatorHubRosterPreviewRowOut,
    OperatorHubRosterPreviewSummaryOut,
    OperatorHubRosterRowResolution,
    ReviewGroupMemberAdd,
)
from app.documents.service import Actor

APPROVAL_TTL = dt.timedelta(hours=1)
ADVISORY_LOCK_KEY = 0xD0CC_090C
SOURCE_FILE_NAME = "operatorhub-employee-extract"
SOURCE_WORKSHEET = "Employee"
SOURCE_SYSTEM = "OPERATORHUB"
EMPLOYMENT_ORGANIZATION = "OperatorHub"
FUNCTION_LABELS = {
    "FINISHING": "Finishing",
    "REACTION": "Reaction",
    "SUPERVISOR": "Supervisor",
}


class OperatorHubRosterImportError(ValueError):
    def __init__(self, error: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.status_code = status_code


def preview_roster(
    db: Session,
    *,
    resolutions: dict[str, OperatorHubRosterRowResolution] | None = None,
    source_url: str | None = None,
) -> OperatorHubRosterPreviewOut:
    """Extract + preview. Rolls back destination writes; source is SELECT-only."""
    destination = sop_import._destination_identity(db)  # noqa: SLF001 — shared guard
    employees = extract_employees(url=source_url)
    digest = _extract_digest(employees)
    by_source, by_number = _roster_indexes(db)
    groups_by_code = _group_index(db)
    memberships_by_employee = _active_memberships(db)
    resolved = resolutions or {}
    number_counts = _count_numbers(employees)

    rows: list[OperatorHubRosterPreviewRowOut] = []
    for index, employee in enumerate(employees, start=1):
        rows.append(
            _preview_row(
                employee,
                excel_row=index,
                by_source=by_source,
                by_number=by_number,
                groups_by_code=groups_by_code,
                memberships_by_employee=memberships_by_employee,
                number_counts=number_counts,
                resolution=resolved.get(employee.source_id) or resolved.get(employee.id),
            )
        )

    summary = _summary(rows)
    return OperatorHubRosterPreviewOut(
        source_database="operator_exam",
        source_worksheet=SOURCE_WORKSHEET,
        source_sha256=digest,
        extracted_count=len(employees),
        destination_database=destination["database"] or "",
        destination_host=destination["host"],
        destination_user=destination["user"],
        notices=[
            ImportWarningOut(
                code="preview_only",
                message=(
                    "OperatorHub roster preview does not write employees until "
                    "approve + confirm execute."
                ),
            ),
            ImportWarningOut(
                code="manual_refresh_only",
                message="Roster sync is manual only. Nothing is imported automatically.",
            ),
            ImportWarningOut(
                code="manual_rows_preserved",
                message="Manually maintained roster records are never overwritten.",
            ),
            ImportWarningOut(
                code="group_changes_require_review",
                message="Group membership changes require explicit review before import.",
            ),
            ImportWarningOut(
                code="destination_identity",
                message=(
                    f"Destination is {destination['database']} "
                    f"@ {destination['host'] or 'unknown-host'} "
                    f"(user {destination['user'] or 'unknown'})."
                ),
            ),
        ],
        summary=summary,
        rows=rows,
        persisted=False,
    )


def create_approval(
    db: Session,
    *,
    approved_source_ids: list[str],
    resolutions: dict[str, OperatorHubRosterRowResolution] | None = None,
    actor: Actor,
    source_url: str | None = None,
) -> ImportApprovalOut:
    preview = preview_roster(db, resolutions=resolutions, source_url=source_url)
    approved = _normalize_approved_ids(approved_source_ids)
    selected = _selected_rows(preview, approved)
    _assert_rows_importable(selected)
    fingerprint = _fingerprint(preview.source_sha256, resolutions or {}, selected)
    summary = _approval_summary(preview, approved)
    now = actor.now
    approval = DocumentImportApproval(
        id=uuid.uuid4(),
        source_file_name=SOURCE_FILE_NAME,
        source_sha256=preview.source_sha256,
        source_worksheet=SOURCE_WORKSHEET,
        options_json=_options_payload(resolutions or {}),
        fingerprint_sha256=fingerprint,
        approved_excel_rows=[row.excel_row for row in selected],
        summary_json={
            **summary.model_dump(mode="json"),
            "approved_source_ids": approved,
            "connector": "operatorhub-roster",
        },
        status="pending",
        created_by=actor.actor_id,
        created_at=now,
        expires_at=now + APPROVAL_TTL,
        used_at=None,
        import_run_id=None,
    )
    db.add(approval)
    db.flush()
    return ImportApprovalOut(
        approval_id=approval.id,
        status="pending",
        source_file_name=approval.source_file_name,
        source_sha256=approval.source_sha256,
        source_worksheet=approval.source_worksheet,
        expires_at=approval.expires_at,
        approved_excel_rows=list(approval.approved_excel_rows),
        summary=summary,
    )


def execute_import(
    db: Session,
    approval_id: uuid.UUID,
    *,
    confirm: bool,
    approved_source_ids: list[str],
    resolutions: dict[str, OperatorHubRosterRowResolution] | None = None,
    actor: Actor,
    source_url: str | None = None,
) -> ImportRunDetailOut:
    if not confirm:
        raise OperatorHubRosterImportError(
            "confirmation_required",
            "Confirm that approved OperatorHub employees should be created or updated.",
        )
    sop_import._destination_identity(db)  # noqa: SLF001
    _advisory_lock(db)
    approval = _locked_approval(db, approval_id)
    _assert_approval_usable(approval, actor.now)

    preview = preview_roster(db, resolutions=resolutions, source_url=source_url)
    if preview.source_sha256 != approval.source_sha256:
        raise OperatorHubRosterImportError(
            "approval_stale",
            "OperatorHub employee extract changed after approval. Preview and approve again.",
            status_code=409,
        )
    if _options_payload(resolutions or {}) != approval.options_json:
        raise OperatorHubRosterImportError(
            "approval_stale",
            "Resolutions changed after approval. Preview and approve again.",
            status_code=409,
        )

    approved = _normalize_approved_ids(approved_source_ids)
    selected = _selected_rows(preview, approved)
    _assert_rows_importable(selected)
    fingerprint = _fingerprint(preview.source_sha256, resolutions or {}, selected)
    if fingerprint != approval.fingerprint_sha256:
        raise OperatorHubRosterImportError(
            "approval_stale",
            "Import-ready rows changed after approval. Preview and approve again.",
            status_code=409,
        )
    expected_rows = sorted(int(v) for v in approval.approved_excel_rows)
    if [row.excel_row for row in selected] != expected_rows:
        raise OperatorHubRosterImportError(
            "approval_stale",
            "Approved employee set does not match this approval.",
            status_code=409,
        )

    run_id = uuid.uuid4()
    started = actor.now
    change_set_id = uuid.uuid4()
    row_results: list[DocumentImportRunRow] = []
    created = updated = skipped = rejected = 0
    messages: list[dict[str, str]] = []
    approved_set = {row.source_id for row in selected}
    groups_by_code = _group_index(db)

    nested = db.begin_nested()
    try:
        for row in preview.rows:
            if row.source_id not in approved_set:
                outcome = "excluded" if not row.import_ready else "skipped"
                if outcome == "skipped":
                    skipped += 1
                row_results.append(
                    _run_row(
                        run_id=run_id,
                        row=row,
                        outcome=outcome,
                        employee_pk=None,
                        message="Not included in the approved import.",
                        approval=approval,
                        imported_at=started,
                        importing_user=actor.actor_id,
                    )
                )
                continue

            if row.disposition == "new_employee":
                employee = _create_employee(db, row, actor=actor)
                _apply_group_membership(
                    db,
                    employee_pk=employee.id,
                    row=row,
                    groups_by_code=groups_by_code,
                    actor=actor,
                )
                created += 1
                row_results.append(
                    _run_row(
                        run_id=run_id,
                        row=row,
                        outcome="created",
                        employee_pk=employee.id,
                        message="Employee created from OperatorHub.",
                        approval=approval,
                        imported_at=started,
                        importing_user=actor.actor_id,
                    )
                )
                continue

            if row.disposition == "potential_update":
                employee = _update_employee(db, row, actor=actor)
                _apply_group_membership(
                    db,
                    employee_pk=employee.id,
                    row=row,
                    groups_by_code=groups_by_code,
                    actor=actor,
                )
                updated += 1
                row_results.append(
                    _run_row(
                        run_id=run_id,
                        row=row,
                        outcome="updated",
                        employee_pk=employee.id,
                        message="Employee updated from OperatorHub.",
                        approval=approval,
                        imported_at=started,
                        importing_user=actor.actor_id,
                    )
                )
                continue

            rejected += 1
            row_results.append(
                _run_row(
                    run_id=run_id,
                    row=row,
                    outcome="rejected",
                    employee_pk=None,
                    message=f"Disposition {row.disposition} cannot be imported.",
                    approval=approval,
                    imported_at=started,
                    importing_user=actor.actor_id,
                )
            )

        finished = dt.datetime.now(dt.UTC)
        status = "nothing_to_apply" if created == 0 and updated == 0 else "applied"
        run = DocumentImportRun(
            run_id=run_id,
            approval_id=approval.id,
            source_file_name=approval.source_file_name,
            source_sha256=approval.source_sha256,
            source_worksheet=SOURCE_WORKSHEET,
            initiated_by=actor.actor_id,
            started_at=started,
            finished_at=finished,
            status=status,
            analyzed_count=len(preview.rows),
            created_count=created,
            updated_count=updated,
            skipped_count=skipped,
            rejected_count=rejected,
            messages=messages,
            change_set_id=change_set_id if status == "applied" else None,
        )
        db.add(run)
        for item in row_results:
            db.add(item)
        approval.status = "used"
        approval.used_at = finished
        approval.import_run_id = run_id
        db.flush()
        nested.commit()
    except (RosterRuleError, IntegrityError, OperatorHubSourceError) as error:
        nested.rollback()
        finished = dt.datetime.now(dt.UTC)
        message = getattr(error, "message", str(error))
        messages.append(
            {"error": getattr(error, "error", "import_failed"), "message": message}
        )
        failed = DocumentImportRun(
            run_id=run_id,
            approval_id=approval.id,
            source_file_name=approval.source_file_name,
            source_sha256=approval.source_sha256,
            source_worksheet=SOURCE_WORKSHEET,
            initiated_by=actor.actor_id,
            started_at=started,
            finished_at=finished,
            status="failed",
            analyzed_count=len(preview.rows),
            created_count=0,
            updated_count=0,
            skipped_count=0,
            rejected_count=len(approved),
            messages=messages,
            change_set_id=None,
        )
        db.add(failed)
        db.flush()
        raise OperatorHubRosterImportError(
            "import_failed", message, status_code=409
        ) from error

    return verify_import_run(db, run_id)


def verify_import_run(db: Session, run_id: uuid.UUID) -> ImportRunDetailOut:
    run = db.scalar(select(DocumentImportRun).where(DocumentImportRun.run_id == run_id))
    if run is None:
        raise OperatorHubRosterImportError(
            "import_run_not_found", "No such import run.", status_code=404
        )
    if run.source_file_name != SOURCE_FILE_NAME:
        raise OperatorHubRosterImportError(
            "import_run_invalid",
            "This import run is not an OperatorHub roster import.",
            status_code=409,
        )
    rows = db.scalars(
        select(DocumentImportRunRow)
        .where(DocumentImportRunRow.run_id == run_id)
        .order_by(DocumentImportRunRow.excel_row)
    ).all()
    return ImportRunDetailOut(
        run_id=run.run_id,
        approval_id=run.approval_id,
        source_file_name=run.source_file_name,
        source_worksheet=run.source_worksheet,
        initiated_by=run.initiated_by,
        started_at=run.started_at,
        finished_at=run.finished_at,
        status=run.status,  # type: ignore[arg-type]
        analyzed_count=run.analyzed_count,
        created_count=run.created_count,
        updated_count=run.updated_count,
        skipped_count=run.skipped_count,
        rejected_count=run.rejected_count,
        messages=list(run.messages or []),
        rows=[
            ImportRunRowOut(
                excel_row=row.excel_row,
                disposition=row.disposition,
                outcome=row.outcome,  # type: ignore[arg-type]
                document_id=row.document_id,
                document_number=row.document_number,
                title=row.title,
                matched_document_id=row.matched_document_id,
                original_source_document_number=row.original_source_document_number,
                message=row.message,
                lineage=dict(row.lineage_json or {}),
            )
            for row in rows
        ],
    )


def list_roster_runs(db: Session, *, limit: int = 50) -> ImportRunListOut:
    rows = db.scalars(
        select(DocumentImportRun)
        .where(DocumentImportRun.source_file_name == SOURCE_FILE_NAME)
        .order_by(DocumentImportRun.started_at.desc(), DocumentImportRun.id.desc())
        .limit(limit)
    ).all()
    return ImportRunListOut(
        items=[
            ImportRunOut(
                run_id=row.run_id,
                approval_id=row.approval_id,
                source_file_name=row.source_file_name,
                source_worksheet=row.source_worksheet,
                initiated_by=row.initiated_by,
                started_at=row.started_at,
                finished_at=row.finished_at,
                status=row.status,  # type: ignore[arg-type]
                analyzed_count=row.analyzed_count,
                created_count=row.created_count,
                updated_count=row.updated_count,
                skipped_count=row.skipped_count,
                rejected_count=row.rejected_count,
                messages=list(row.messages or []),
            )
            for row in rows
        ]
    )


# --- Preview helpers --------------------------------------------------------------


def _extract_digest(employees: list[OperatorHubEmployeeRow]) -> str:
    payload = [
        {
            "id": row.id,
            "employee_number": row.employee_number,
            "first_name": row.first_name,
            "last_name": row.last_name,
            "display_name": row.display_name,
            "preferred_name": row.preferred_name,
            "shift": row.shift,
            "team": row.team,
            "production_area": row.production_area,
            "employee_type": row.employee_type,
            "employment_status": row.employment_status,
            "is_active": row.is_active,
            "is_archived": row.is_archived,
        }
        for row in employees
    ]
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _roster_indexes(
    db: Session,
) -> tuple[dict[str, ReviewEmployee], dict[str, list[ReviewEmployee]]]:
    rows = list(db.scalars(select(ReviewEmployee)))
    by_source: dict[str, ReviewEmployee] = {}
    by_number: dict[str, list[ReviewEmployee]] = {}
    for row in rows:
        if row.external_source_id:
            by_source[row.external_source_id] = row
        number = (row.employee_number or "").strip()
        if number:
            by_number.setdefault(number, []).append(row)
    return by_source, by_number


def _group_index(db: Session) -> dict[str, ReviewGroup]:
    rows = list(db.scalars(select(ReviewGroup).where(ReviewGroup.active.is_(True))))
    return {row.code: row for row in rows}


def _active_memberships(db: Session) -> dict[int, list[ReviewGroupMember]]:
    rows = list(
        db.scalars(select(ReviewGroupMember).where(ReviewGroupMember.active.is_(True)))
    )
    out: dict[int, list[ReviewGroupMember]] = {}
    for row in rows:
        out.setdefault(row.employee_id, []).append(row)
    return out


def _count_numbers(employees: list[OperatorHubEmployeeRow]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in employees:
        number = row.employee_number.strip()
        if number:
            counts[number] = counts.get(number, 0) + 1
    return counts


def _normalize_function_code(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    upper = text.upper()
    if upper in REVIEW_GROUP_FUNCTIONS:
        return upper
    for code, label in FUNCTION_LABELS.items():
        if text.casefold() == label.casefold():
            return code
    return None


def _normalize_shift_code(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip().upper()
    if not text:
        return None
    if text in REVIEW_SHIFTS:
        return text
    return None


def _function_label(code: str | None) -> str | None:
    if not code:
        return None
    return FUNCTION_LABELS.get(code, code)


def _preview_row(
    employee: OperatorHubEmployeeRow,
    *,
    excel_row: int,
    by_source: dict[str, ReviewEmployee],
    by_number: dict[str, list[ReviewEmployee]],
    groups_by_code: dict[str, ReviewGroup],
    memberships_by_employee: dict[int, list[ReviewGroupMember]],
    number_counts: dict[str, int],
    resolution: OperatorHubRosterRowResolution | None,
) -> OperatorHubRosterPreviewRowOut:
    warnings: list[ImportWarningOut] = []
    exception_types: list[str] = []

    parsed = employee.parsed_name
    first_name = parsed.first_name
    last_name = parsed.last_name
    full_name = parsed.full_name
    original_imported_name = parsed.original or None
    name_parse_status = parsed.status
    if resolution and resolution.first_name and resolution.first_name.strip():
        first_name = title_case_name_part(resolution.first_name)
    if resolution and resolution.last_name and resolution.last_name.strip():
        last_name = title_case_name_part(resolution.last_name)
    if first_name and last_name:
        full_name = compose_full_name(first_name, last_name)
        name_parse_status = "ok"
    elif resolution and resolution.full_name and resolution.full_name.strip():
        # Legacy resolution override only when structured parts are unavailable.
        full_name = resolution.full_name.strip()

    employee_number = employee.employee_number.strip()
    if resolution and resolution.employee_number is not None:
        employee_number = resolution.employee_number.strip()

    shift = map_employee_shift(employee)
    if resolution and resolution.shift is not None:
        shift = _normalize_shift_code(resolution.shift)

    function_code = map_employee_function(employee)
    if resolution and resolution.functional_area is not None:
        function_code = _normalize_function_code(resolution.functional_area)
    functional_area = _function_label(function_code)

    active = employee_is_active_in_source(employee)
    if resolution and resolution.active is not None:
        active = resolution.active

    proposed_email: str | None = None
    try:
        proposed_email = normalize_email(employee.email)
    except ValueError:
        warnings.append(
            ImportWarningOut(
                code="invalid_source_email",
                message="OperatorHub email is present but not a valid address; it will be ignored.",
            )
        )
        exception_types.append("invalid_source_email")

    if not proposed_email:
        warnings.append(
            ImportWarningOut(
                code="missing_email",
                message="No email on the OperatorHub employee record (paper distribution may be required).",
            )
        )
        exception_types.append("missing_email")

    proposed_group = proposed_review_group_code(shift, function_code)
    apply_group = True if resolution is None else resolution.apply_group_membership
    if resolution and resolution.proposed_group_code is not None:
        override = resolution.proposed_group_code.strip().upper()
        proposed_group = override or None
    if not apply_group:
        proposed_group = None

    proposed_group_id: int | None = None
    proposed_group_name: str | None = None
    if proposed_group:
        group = groups_by_code.get(proposed_group)
        if group is None:
            warnings.append(
                ImportWarningOut(
                    code="proposed_group_missing",
                    message=f"Proposed group {proposed_group} is not in the active roster groups.",
                )
            )
            exception_types.append("proposed_group_missing")
            proposed_group = None
        else:
            proposed_group_id = group.id
            proposed_group_name = group.name

    if not full_name or not (first_name and last_name):
        warnings.append(
            ImportWarningOut(
                code="missing_name",
                message="First and last name could not be determined confidently.",
            )
        )
        exception_types.append("missing_name")
        name_parse_status = "needs_review"
    if first_name and len(first_name) > MAX_EMPLOYEE_FIRST_NAME:
        warnings.append(
            ImportWarningOut(
                code="name_too_long",
                message=f"First name exceeds {MAX_EMPLOYEE_FIRST_NAME} characters.",
            )
        )
        exception_types.append("name_too_long")
    if last_name and len(last_name) > MAX_EMPLOYEE_LAST_NAME:
        warnings.append(
            ImportWarningOut(
                code="name_too_long",
                message=f"Last name exceeds {MAX_EMPLOYEE_LAST_NAME} characters.",
            )
        )
        exception_types.append("name_too_long")
    elif full_name and len(full_name) > MAX_EMPLOYEE_FULL_NAME:
        warnings.append(
            ImportWarningOut(
                code="name_too_long",
                message=f"Name exceeds {MAX_EMPLOYEE_FULL_NAME} characters.",
            )
        )
        exception_types.append("name_too_long")
    if name_parse_status == "needs_review" and "missing_name" not in exception_types:
        warnings.append(
            ImportWarningOut(
                code="name_needs_review",
                message=parsed.reason or "Name requires manual review before import.",
            )
        )
        exception_types.append("name_needs_review")

    if not employee_number:
        warnings.append(
            ImportWarningOut(
                code="missing_employee_number",
                message="Employee number is missing.",
            )
        )
        exception_types.append("missing_employee_number")
    elif len(employee_number) > MAX_EMPLOYEE_NUMBER:
        warnings.append(
            ImportWarningOut(
                code="employee_number_too_long",
                message=f"Employee number exceeds {MAX_EMPLOYEE_NUMBER} characters.",
            )
        )
        exception_types.append("employee_number_too_long")

    if shift is None:
        warnings.append(
            ImportWarningOut(
                code="missing_shift",
                message="Shift A–D could not be determined from OperatorHub.",
            )
        )
        exception_types.append("missing_shift")
    if function_code is None:
        warnings.append(
            ImportWarningOut(
                code="missing_function",
                message="Functional area (Finishing/Reaction/Supervisor) could not be determined.",
            )
        )
        exception_types.append("missing_function")
    if functional_area and len(functional_area) > MAX_FUNCTIONAL_AREA:
        warnings.append(
            ImportWarningOut(
                code="functional_area_too_long",
                message=f"Functional area exceeds {MAX_FUNCTIONAL_AREA} characters.",
            )
        )
        exception_types.append("functional_area_too_long")

    if not active:
        warnings.append(
            ImportWarningOut(
                code="inactive_source_employee",
                message="OperatorHub marks this employee inactive or archived.",
            )
        )
        exception_types.append("inactive_source_employee")

    duplicate_in_extract = bool(
        employee_number and number_counts.get(employee_number, 0) > 1
    )
    if duplicate_in_extract:
        warnings.append(
            ImportWarningOut(
                code="duplicate_employee_number_in_extract",
                message="Employee number appears more than once in the OperatorHub extract.",
            )
        )
        exception_types.append("duplicate_employee_number_in_extract")

    matched = by_source.get(employee.source_id)
    match_via: str | None = None
    disposition = "new_employee"
    current_group_codes: list[str] = []
    matched_employee_id: int | None = None
    current_email: str | None = None
    current_email_origin: str | None = None
    email_change = False
    email_overwrite_requires_review = False
    current_first_name: str | None = None
    current_last_name: str | None = None
    current_full_name: str | None = None
    current_name_origin: str | None = None
    name_change = False
    name_overwrite_requires_review = False

    if matched is not None:
        disposition = "potential_update"
        match_via = "external_source_id"
        matched_employee_id = matched.id
        current_email = matched.email
        current_email_origin = matched.email_origin
        current_first_name = matched.first_name
        current_last_name = matched.last_name
        current_full_name = matched.full_name
        current_name_origin = matched.name_origin
        group_id_to_code = {group.id: group.code for group in groups_by_code.values()}
        current_group_codes = [
            group_id_to_code[membership.group_id]
            for membership in memberships_by_employee.get(matched.id, [])
            if membership.group_id in group_id_to_code
        ]
        email_change = (proposed_email or None) != (current_email or None)
        if (
            email_change
            and proposed_email
            and current_email
            and current_email_origin == "manual"
            and proposed_email != current_email
        ):
            email_overwrite_requires_review = True
            warnings.append(
                ImportWarningOut(
                    code="email_overwrite_requires_review",
                    message=(
                        f"Manually maintained email {current_email} would be replaced by "
                        f"OperatorHub {proposed_email}. Confirm before importing."
                    ),
                )
            )
            exception_types.append("email_overwrite_requires_review")
        elif email_change and proposed_email:
            warnings.append(
                ImportWarningOut(
                    code="email_change",
                    message=(
                        f"Email will change from {current_email or '(none)'} to {proposed_email}."
                    ),
                )
            )
            exception_types.append("email_change")

        name_change = (first_name or None) != (current_first_name or None) or (
            last_name or None
        ) != (current_last_name or None)
        if (
            name_change
            and first_name
            and last_name
            and current_name_origin == "manual"
            and (
                (current_first_name or current_last_name)
                and (
                    first_name != (current_first_name or "")
                    or last_name != (current_last_name or "")
                )
            )
        ):
            name_overwrite_requires_review = True
            warnings.append(
                ImportWarningOut(
                    code="name_overwrite_requires_review",
                    message=(
                        f"Manually maintained name {current_full_name} would be replaced by "
                        f"{full_name}. Confirm before importing."
                    ),
                )
            )
            exception_types.append("name_overwrite_requires_review")
        elif name_change and first_name and last_name:
            warnings.append(
                ImportWarningOut(
                    code="name_change",
                    message=(
                        f"Name will change from {current_full_name or '(none)'} to {full_name}."
                    ),
                )
            )
            exception_types.append("name_change")

    number_matches = by_number.get(employee_number, []) if employee_number else []
    manual_conflicts = [
        row for row in number_matches if row.source_system == "MANUAL" and row is not matched
    ]
    other_oh = [
        row
        for row in number_matches
        if row.source_system == SOURCE_SYSTEM
        and row.external_source_id != employee.source_id
        and row is not matched
    ]

    if matched is None and other_oh:
        # Same employee number already linked to a different OperatorHub UUID.
        disposition = "manual_review"
        match_via = "employee_number_conflict"
        matched_employee_id = other_oh[0].id
        warnings.append(
            ImportWarningOut(
                code="employee_number_conflict",
                message=(
                    "Employee number already belongs to a different OperatorHub "
                    "roster record."
                ),
            )
        )
        exception_types.append("employee_number_conflict")
    elif matched is None and manual_conflicts:
        disposition = "preserve_manual"
        match_via = "manual_employee_number"
        matched_employee_id = manual_conflicts[0].id
        warnings.append(
            ImportWarningOut(
                code="preserve_manual_record",
                message=(
                    "A manually maintained roster record uses this employee number. "
                    "It will not be overwritten."
                ),
            )
        )
        exception_types.append("preserve_manual_record")
    elif matched is None and duplicate_in_extract:
        disposition = "duplicate_in_extract"

    group_change_requires_review = False
    if (
        matched_employee_id is not None
        and proposed_group
        and current_group_codes
        and proposed_group not in current_group_codes
    ):
        group_change_requires_review = True
        warnings.append(
            ImportWarningOut(
                code="group_change_requires_review",
                message=(
                    f"Current group(s) {', '.join(current_group_codes)} differ from "
                    f"proposed {proposed_group}. Confirm before importing."
                ),
            )
        )
        exception_types.append("group_change_requires_review")

    blocking = {
        "missing_name",
        "name_too_long",
        "missing_employee_number",
        "employee_number_too_long",
        "functional_area_too_long",
        "duplicate_employee_number_in_extract",
        "employee_number_conflict",
        "preserve_manual_record",
        "proposed_group_missing",
    }
    unresolved = set(exception_types) & blocking
    if group_change_requires_review:
        confirmed = bool(resolution and resolution.confirm_group_change)
        if not confirmed and apply_group:
            unresolved.add("group_change_requires_review")
        elif confirmed:
            unresolved.discard("group_change_requires_review")
    if email_overwrite_requires_review:
        confirmed_email = bool(resolution and resolution.confirm_email_overwrite)
        if not confirmed_email:
            unresolved.add("email_overwrite_requires_review")
        else:
            unresolved.discard("email_overwrite_requires_review")
    if name_overwrite_requires_review:
        confirmed_name = bool(resolution and resolution.confirm_name_overwrite)
        if not confirmed_name:
            unresolved.add("name_overwrite_requires_review")
        else:
            unresolved.discard("name_overwrite_requires_review")

    # Missing shift/function/email are informational unless overwrite confirmation is required.
    # Incomplete mapping → no group proposal; employee can still import.
    # name_needs_review is informational when structured first/last are still present.

    resolution_status: str
    if not exception_types:
        resolution_status = "clear"
    elif unresolved:
        resolution_status = "unresolved"
    else:
        resolution_status = "resolved"

    import_ready = (
        disposition in {"new_employee", "potential_update"}
        and not unresolved
        and "missing_name" not in exception_types
        and "missing_employee_number" not in exception_types
    )

    return OperatorHubRosterPreviewRowOut(
        excel_row=excel_row,
        source_id=employee.source_id,
        operatorhub_employee_uuid=employee.id,
        disposition=disposition,  # type: ignore[arg-type]
        employee_number=employee_number or None,
        full_name=full_name or None,
        first_name=first_name,
        last_name=last_name,
        original_imported_name=original_imported_name,
        name_parse_status=name_parse_status,
        current_first_name=current_first_name,
        current_last_name=current_last_name,
        current_full_name=current_full_name,
        current_name_origin=current_name_origin,
        name_change=name_change,
        name_overwrite_requires_review=name_overwrite_requires_review
        and not bool(resolution and resolution.confirm_name_overwrite),
        active=active,
        shift=shift,
        functional_area=functional_area,
        email=proposed_email,
        current_email=current_email,
        current_email_origin=current_email_origin,
        email_change=email_change,
        email_overwrite_requires_review=email_overwrite_requires_review
        and not bool(resolution and resolution.confirm_email_overwrite),
        supervisor_designation=function_code == "SUPERVISOR",
        proposed_group_code=proposed_group,
        proposed_group_id=proposed_group_id,
        proposed_group_name=proposed_group_name,
        apply_group_membership=apply_group and proposed_group is not None,
        current_group_codes=current_group_codes,
        matched_employee_id=matched_employee_id,
        match_via=match_via,
        warnings=warnings,
        exception_types=exception_types,
        resolution_status=resolution_status,  # type: ignore[arg-type]
        import_ready=import_ready,
        resolution_reason=resolution.reason if resolution else None,
    )


def _summary(rows: list[OperatorHubRosterPreviewRowOut]) -> OperatorHubRosterPreviewSummaryOut:
    return OperatorHubRosterPreviewSummaryOut(
        total_rows=len(rows),
        import_ready_records=sum(1 for row in rows if row.import_ready),
        attention_records=sum(1 for row in rows if not row.import_ready or row.exception_types),
        new_employees=sum(1 for row in rows if row.disposition == "new_employee"),
        potential_updates=sum(1 for row in rows if row.disposition == "potential_update"),
        manual_review=sum(
            1
            for row in rows
            if row.disposition in {"manual_review", "preserve_manual", "duplicate_in_extract"}
        ),
        inactive_employees=sum(
            1 for row in rows if "inactive_source_employee" in row.exception_types
        ),
        missing_shift=sum(1 for row in rows if "missing_shift" in row.exception_types),
        missing_function=sum(1 for row in rows if "missing_function" in row.exception_types),
        duplicate_employee_numbers=sum(
            1
            for row in rows
            if "duplicate_employee_number_in_extract" in row.exception_types
            or "employee_number_conflict" in row.exception_types
        ),
        preserve_manual=sum(1 for row in rows if row.disposition == "preserve_manual"),
        group_changes_requiring_review=sum(
            1 for row in rows if "group_change_requires_review" in row.exception_types
        ),
        email_changes=sum(1 for row in rows if row.email_change),
        email_overwrites_requiring_review=sum(
            1 for row in rows if row.email_overwrite_requires_review
        ),
        missing_email=sum(1 for row in rows if "missing_email" in row.exception_types),
        name_changes=sum(1 for row in rows if row.name_change),
        name_overwrites_requiring_review=sum(
            1 for row in rows if row.name_overwrite_requires_review
        ),
        names_needing_review=sum(
            1 for row in rows if "name_needs_review" in row.exception_types
        ),
    )


# --- Execute helpers --------------------------------------------------------------


def _create_employee(
    db: Session, row: OperatorHubRosterPreviewRowOut, *, actor: Actor
) -> ReviewEmployee:
    employee = ReviewEmployee(
        employee_id=uuid.uuid4(),
        employee_number=row.employee_number,
        full_name=row.full_name or row.employee_number or "Unknown",
        first_name=row.first_name,
        last_name=row.last_name,
        original_imported_name=row.original_imported_name,
        name_origin="operatorhub" if row.first_name and row.last_name else None,
        name_parse_status=row.name_parse_status or ("ok" if row.first_name and row.last_name else "needs_review"),
        employment_organization=EMPLOYMENT_ORGANIZATION,
        source_system=SOURCE_SYSTEM,
        external_source_id=row.source_id,
        active=row.active,
        shift=row.shift,
        functional_area=row.functional_area,
        email=row.email,
        email_origin="operatorhub" if row.email else None,
        email_verified=False,
        created_at=actor.now,
        created_by=actor.actor_id,
        updated_at=actor.now,
        updated_by=actor.actor_id,
    )
    db.add(employee)
    db.flush()
    return employee


def _update_employee(
    db: Session, row: OperatorHubRosterPreviewRowOut, *, actor: Actor
) -> ReviewEmployee:
    if row.matched_employee_id is None:
        raise OperatorHubRosterImportError(
            "matched_employee_missing",
            "Potential update is missing a matched roster employee.",
        )
    employee = db.get(ReviewEmployee, row.matched_employee_id, with_for_update=True)
    if employee is None:
        raise OperatorHubRosterImportError(
            "matched_employee_missing",
            "Matched roster employee no longer exists.",
            status_code=409,
        )
    if employee.source_system != SOURCE_SYSTEM:
        raise OperatorHubRosterImportError(
            "preserve_manual_record",
            "Refusing to overwrite a non-OperatorHub roster record.",
            status_code=409,
        )
    employee.employee_number = row.employee_number
    # Apply OperatorHub names when present. Manual overwrite requires confirmation.
    if row.first_name and row.last_name and not row.name_overwrite_requires_review:
        employee.first_name = row.first_name
        employee.last_name = row.last_name
        employee.full_name = row.full_name or compose_full_name(row.first_name, row.last_name)
        employee.name_origin = "operatorhub"
        employee.name_parse_status = row.name_parse_status or "ok"
        if row.original_imported_name and not employee.original_imported_name:
            employee.original_imported_name = row.original_imported_name
    elif row.full_name and employee.name_origin != "manual":
        employee.full_name = row.full_name
    employee.employment_organization = EMPLOYMENT_ORGANIZATION
    employee.external_source_id = row.source_id
    employee.active = row.active
    employee.shift = row.shift
    employee.functional_area = row.functional_area
    # Apply OperatorHub email when present. Never clear a roster email when OH is blank.
    # Manual overwrite requires confirm_email_overwrite (enforced via import_ready).
    if row.email:
        email_changed = row.email != employee.email
        employee.email = row.email
        employee.email_origin = "operatorhub"
        if email_changed:
            employee.email_verified = False
    employee.updated_at = actor.now
    employee.updated_by = actor.actor_id
    db.flush()
    return employee


def _apply_group_membership(
    db: Session,
    *,
    employee_pk: int,
    row: OperatorHubRosterPreviewRowOut,
    groups_by_code: dict[str, ReviewGroup],
    actor: Actor,
) -> None:
    """Apply proposed group membership without touching review assignment snapshots."""
    if not row.apply_group_membership or not row.proposed_group_code:
        return
    group = groups_by_code.get(row.proposed_group_code)
    if group is None:
        raise OperatorHubRosterImportError(
            "proposed_group_missing",
            f"Group {row.proposed_group_code} is not available.",
            status_code=409,
        )

    active_members = list(
        db.scalars(
            select(ReviewGroupMember)
            .where(
                ReviewGroupMember.employee_id == employee_pk,
                ReviewGroupMember.active.is_(True),
            )
            .with_for_update()
        )
    )
    already_in_target = any(member.group_id == group.id for member in active_members)
    if already_in_target and len(active_members) == 1:
        return

    # Leave other active memberships (reviewed group change).
    for member in active_members:
        if member.group_id != group.id:
            remove_group_member(db, member.group_id, member.id, actor)

    if not already_in_target:
        add_group_member(
            db,
            group.id,
            ReviewGroupMemberAdd(employee_id=employee_pk),
            actor,
        )


def _run_row(
    *,
    run_id: uuid.UUID,
    row: OperatorHubRosterPreviewRowOut,
    outcome: str,
    employee_pk: int | None,
    message: str,
    approval: DocumentImportApproval,
    imported_at: dt.datetime,
    importing_user: str,
) -> DocumentImportRunRow:
    return DocumentImportRunRow(
        run_id=run_id,
        excel_row=row.excel_row,
        disposition=row.disposition,
        outcome=outcome,
        document_id=employee_pk,
        document_number=row.employee_number,
        title=row.full_name,
        matched_document_id=row.matched_employee_id,
        original_source_document_number=row.employee_number,
        message=message,
        lineage_json={
            "connector": "operatorhub-roster",
            "source_id": row.source_id,
            "operatorhub_employee_uuid": row.operatorhub_employee_uuid,
            "approval_id": str(approval.id),
            "imported_at": imported_at.isoformat(),
            "importing_user": importing_user,
            "match_via": row.match_via,
            "proposed_group_code": row.proposed_group_code,
            "apply_group_membership": row.apply_group_membership,
            # Explicit: import never mutates historical review assignment snapshots.
            "preserves_review_assignment_snapshots": True,
        },
    )


def _options_payload(
    resolutions: dict[str, OperatorHubRosterRowResolution],
) -> dict[str, Any]:
    return {
        "connector": "operatorhub-roster",
        "row_resolutions": {
            key: value.model_dump(mode="json") for key, value in sorted(resolutions.items())
        },
    }


def _fingerprint(
    source_sha256: str,
    resolutions: dict[str, OperatorHubRosterRowResolution],
    selected: list[OperatorHubRosterPreviewRowOut],
) -> str:
    payload = {
        "source_sha256": source_sha256,
        "options": _options_payload(resolutions),
        "approved": [
            {
                "source_id": row.source_id,
                "excel_row": row.excel_row,
                "disposition": row.disposition,
                "employee_number": row.employee_number,
                "full_name": row.full_name,
                "active": row.active,
                "shift": row.shift,
                "functional_area": row.functional_area,
                "proposed_group_code": row.proposed_group_code,
                "apply_group_membership": row.apply_group_membership,
            }
            for row in selected
        ],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalize_approved_ids(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        key = value.strip()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(key)
    if not out:
        raise OperatorHubRosterImportError(
            "approved_source_ids_required",
            "Select at least one import-ready employee.",
        )
    return out


def _selected_rows(
    preview: OperatorHubRosterPreviewOut, approved: list[str]
) -> list[OperatorHubRosterPreviewRowOut]:
    by_id = {row.source_id: row for row in preview.rows}
    missing = [source_id for source_id in approved if source_id not in by_id]
    if missing:
        raise OperatorHubRosterImportError(
            "approved_source_unknown",
            f"Unknown source id(s): {', '.join(missing[:5])}.",
        )
    return sorted((by_id[source_id] for source_id in approved), key=lambda row: row.excel_row)


def _assert_rows_importable(rows: list[OperatorHubRosterPreviewRowOut]) -> None:
    not_ready = [row.source_id for row in rows if not row.import_ready]
    if not_ready:
        raise OperatorHubRosterImportError(
            "rows_not_import_ready",
            "One or more approved employees still require exception review.",
        )
    bad = [
        row.source_id
        for row in rows
        if row.disposition not in {"new_employee", "potential_update"}
    ]
    if bad:
        raise OperatorHubRosterImportError(
            "rows_not_importable",
            "Only new employees and potential updates can be imported.",
        )


def _approval_summary(
    preview: OperatorHubRosterPreviewOut, approved: list[str]
) -> ImportApprovalSummaryOut:
    approved_set = set(approved)
    selected = [row for row in preview.rows if row.source_id in approved_set]
    return ImportApprovalSummaryOut(
        total_rows=preview.summary.total_rows,
        new_documents=preview.summary.new_employees,
        existing_documents=preview.summary.potential_updates,
        potential_updates=preview.summary.potential_updates,
        excluded_records=preview.summary.total_rows - len(selected),
        duplicate_records=preview.summary.duplicate_employee_numbers,
        import_ready_records=preview.summary.import_ready_records,
        approved_creates=sum(1 for row in selected if row.disposition == "new_employee"),
        approved_updates=sum(
            1 for row in selected if row.disposition == "potential_update"
        ),
        requires_attention=preview.summary.attention_records,
    )


def _advisory_lock(db: Session) -> None:
    locked = db.execute(
        text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": ADVISORY_LOCK_KEY}
    ).scalar()
    if not locked:
        raise OperatorHubRosterImportError(
            "import_in_progress",
            "Another OperatorHub roster import is already running.",
            status_code=409,
        )


def _locked_approval(db: Session, approval_id: uuid.UUID) -> DocumentImportApproval:
    approval = db.scalar(
        select(DocumentImportApproval)
        .where(DocumentImportApproval.id == approval_id)
        .with_for_update()
    )
    if approval is None:
        raise OperatorHubRosterImportError(
            "approval_not_found", "No such import approval.", status_code=404
        )
    if approval.source_file_name != SOURCE_FILE_NAME:
        raise OperatorHubRosterImportError(
            "approval_invalid",
            "This approval is not an OperatorHub roster approval.",
            status_code=409,
        )
    return approval


def _assert_approval_usable(approval: DocumentImportApproval, now: dt.datetime) -> None:
    if approval.status != "pending":
        raise OperatorHubRosterImportError(
            "approval_invalid",
            "This import approval is no longer valid.",
            status_code=409,
        )
    if approval.expires_at <= now:
        approval.status = "expired"
        raise OperatorHubRosterImportError(
            "approval_expired",
            "This import approval expired. Preview and approve again.",
            status_code=409,
        )
