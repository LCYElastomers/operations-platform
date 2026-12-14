"""OperatorHub SOP import connector (DOCCTRL-090).

Workflow: Extract → Preview → Resolve Exceptions → Approve → Import → Verify.
Execute never runs automatically; callers must confirm.

Destination rules:
- ENVIRONMENT != production: never write to ``operations_platform`` (DEV/test only).
- ENVIRONMENT == production: destination must be ``operations_platform``.
There is no global bypass flag. Preview always rolls back destination writes.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.documents.models import (
    ControlledDocument,
    Department,
    DocumentImportApproval,
    DocumentImportRun,
    DocumentImportRunRow,
)
from app.documents.operatorhub_source import (
    OperatorHubSopRow,
    OperatorHubSourceError,
    extract_sops,
    sharepoint_url_is_https,
    source_id_for_uuid,
)
from app.documents.reference import MAX_DOCUMENT_NUMBER, MAX_SHAREPOINT_URL
from app.documents.register_service import (
    DocumentConflictError,
    DocumentNotFoundError,
    DocumentRuleError,
    archive_controlled_document,
    create_controlled_document,
    normalize_document_number_key,
    update_controlled_document,
    validate_sharepoint_url,
)
from app.documents.schemas import (
    ControlledDocumentArchive,
    ControlledDocumentCreate,
    ControlledDocumentUpdate,
    ImportApprovalOut,
    ImportApprovalSummaryOut,
    ImportRunDetailOut,
    ImportRunListOut,
    ImportRunOut,
    ImportRunRowOut,
    ImportWarningOut,
    OperatorHubPreviewOut,
    OperatorHubPreviewRowOut,
    OperatorHubPreviewSummaryOut,
    OperatorHubRowResolution,
)
from app.documents.service import Actor

APPROVAL_TTL = dt.timedelta(hours=1)
ADVISORY_LOCK_KEY = 0xD0CC_090A
SOURCE_FILE_NAME = "operatorhub-sop-extract"
SOURCE_WORKSHEET = "Sop"
PROD_CODE = "PROD"
DOCUMENT_TYPE = "sop"
DEFAULT_OWNER = "Production"
SCHEDULE_CHANGE_REASON = "Document Control OperatorHub SOP import"
NUMBER_ANOMALY_RE = re.compile(r"(https?://|\.aspx|\.xlsx|\.xls|\.pdf)", re.I)
PRODUCTION_DESTINATION = "operations_platform"


class OperatorHubImportError(ValueError):
    def __init__(self, error: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.status_code = status_code


def preview_operatorhub(
    db: Session,
    *,
    resolutions: dict[str, OperatorHubRowResolution] | None = None,
    source_url: str | None = None,
) -> OperatorHubPreviewOut:
    """Extract + preview. Rolls back destination writes; source is SELECT-only."""
    prod = _prod_department(db)
    sops = extract_sops(url=source_url)
    digest = _extract_digest(sops)
    register = _register_index(db, department_id=prod.id)
    by_source = _source_index(db)
    resolved = resolutions or {}

    rows: list[OperatorHubPreviewRowOut] = []
    for index, sop in enumerate(sops, start=1):
        try:
            rows.append(
                _preview_row(
                    sop,
                    excel_row=index,
                    prod=prod,
                    register=register,
                    by_source=by_source,
                    resolution=resolved.get(sop.id),
                )
            )
        except DocumentRuleError as error:
            # Row-level register rules must never abort the whole preview.
            rows.append(
                _preview_row_rule_failure(
                    sop,
                    excel_row=index,
                    prod=prod,
                    error=error,
                )
            )

    summary = _summary(rows)
    destination = _destination_identity(db)
    return OperatorHubPreviewOut(
        source_database="operator_exam",
        source_worksheet=SOURCE_WORKSHEET,
        source_sha256=digest,
        extracted_count=len(sops),
        destination_database=destination["database"],
        destination_host=destination["host"],
        destination_user=destination["user"],
        department_code=prod.code,
        department_id=prod.id,
        department_name=prod.name,
        notices=[
            ImportWarningOut(
                code="preview_only",
                message="OperatorHub import preview does not write documents until approve + confirm execute.",
            ),
            ImportWarningOut(
                code="revision_policy",
                message="Missing revisions stay blank (Not Verified). Revisions are never invented.",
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
    resolutions: dict[str, OperatorHubRowResolution] | None = None,
    actor: Actor,
    source_url: str | None = None,
) -> ImportApprovalOut:
    preview = preview_operatorhub(db, resolutions=resolutions, source_url=source_url)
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
    resolutions: dict[str, OperatorHubRowResolution] | None = None,
    actor: Actor,
    source_url: str | None = None,
) -> ImportRunDetailOut:
    if not confirm:
        raise OperatorHubImportError(
            "confirmation_required",
            "Confirm that approved OperatorHub SOPs should be created or updated.",
        )
    # Destination/source identity before any write lock or mutation.
    _destination_identity(db)
    _advisory_lock(db)
    approval = _locked_approval(db, approval_id)
    _assert_approval_usable(approval, actor.now)

    preview = preview_operatorhub(db, resolutions=resolutions, source_url=source_url)
    if preview.source_sha256 != approval.source_sha256:
        raise OperatorHubImportError(
            "approval_stale",
            "OperatorHub extract changed after approval. Preview and approve again.",
            status_code=409,
        )
    if _options_payload(resolutions or {}) != approval.options_json:
        raise OperatorHubImportError(
            "approval_stale",
            "Resolutions changed after approval. Preview and approve again.",
            status_code=409,
        )

    approved = _normalize_approved_ids(approved_source_ids)
    selected = _selected_rows(preview, approved)
    _assert_rows_importable(selected)
    fingerprint = _fingerprint(preview.source_sha256, resolutions or {}, selected)
    if fingerprint != approval.fingerprint_sha256:
        raise OperatorHubImportError(
            "approval_stale",
            "Import-ready rows changed after approval. Preview and approve again.",
            status_code=409,
        )
    expected_rows = sorted(int(v) for v in approval.approved_excel_rows)
    if [row.excel_row for row in selected] != expected_rows:
        raise OperatorHubImportError(
            "approval_stale",
            "Approved SOP set does not match this approval.",
            status_code=409,
        )

    run_id = uuid.uuid4()
    started = actor.now
    change_set_id = uuid.uuid4()
    row_results: list[DocumentImportRunRow] = []
    created = updated = skipped = rejected = 0
    messages: list[dict[str, str]] = []
    approved_set = {row.source_id for row in selected}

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
                        document_id=None,
                        message="Not included in the approved import.",
                        approval=approval,
                        imported_at=started,
                        importing_user=actor.actor_id,
                    )
                )
                continue

            if row.disposition == "new_document":
                document = _create_row(db, row, actor=actor)
                created += 1
                row_results.append(
                    _run_row(
                        run_id=run_id,
                        row=row,
                        outcome="created",
                        document_id=document.id,
                        message="Document created from OperatorHub SOP.",
                        approval=approval,
                        imported_at=started,
                        importing_user=actor.actor_id,
                    )
                )
                continue

            if row.disposition == "potential_update":
                document = _update_row(db, row, actor=actor)
                updated += 1
                row_results.append(
                    _run_row(
                        run_id=run_id,
                        row=row,
                        outcome="updated",
                        document_id=document.id,
                        message="Document updated from OperatorHub SOP.",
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
                    document_id=None,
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
    except (
        DocumentRuleError,
        DocumentConflictError,
        DocumentNotFoundError,
        IntegrityError,
        OperatorHubSourceError,
    ) as error:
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
        raise OperatorHubImportError("import_failed", message, status_code=409) from error

    return verify_import_run(db, run_id)


def verify_import_run(db: Session, run_id: uuid.UUID) -> ImportRunDetailOut:
    run = db.scalar(select(DocumentImportRun).where(DocumentImportRun.run_id == run_id))
    if run is None:
        raise OperatorHubImportError(
            "import_run_not_found", "No such import run.", status_code=404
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


def list_operatorhub_runs(db: Session, *, limit: int = 50) -> ImportRunListOut:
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


def assert_destination_allows_operatorhub_import(
    *,
    live_database: str,
    configured_database: str | None,
    environment: str,
) -> None:
    """Refuse mismatched destination / environment pairs with a clear error.

    - Non-production processes may never target ``operations_platform``.
    - Production may only target ``operations_platform``.
    No ``ALLOW_PRODUCTION_IMPORT`` (or similar) bypass exists.
    """
    env = environment.strip().casefold()
    live = live_database.strip()
    configured = configured_database.strip() if configured_database else None

    if env == "production":
        if live != PRODUCTION_DESTINATION:
            raise OperatorHubImportError(
                "destination_refused",
                "Production OperatorHub import requires destination database "
                f"{PRODUCTION_DESTINATION!r} (live session is {live!r}).",
                status_code=503,
            )
        if configured is not None and configured != PRODUCTION_DESTINATION:
            raise OperatorHubImportError(
                "destination_refused",
                "Production OperatorHub import requires DATABASE_URL database "
                f"{PRODUCTION_DESTINATION!r} (configured {configured!r}).",
                status_code=503,
            )
        return

    if live == PRODUCTION_DESTINATION or configured == PRODUCTION_DESTINATION:
        raise OperatorHubImportError(
            "destination_refused",
            "OperatorHub import refuses live operations_platform when "
            f"ENVIRONMENT={environment!r}. Use operations_platform_dev.",
            status_code=503,
        )


def _destination_identity(db: Session) -> dict[str, str | None]:
    """Expose verified destination identity from the live session + settings."""
    who = db.execute(text("SELECT current_database(), current_user")).one()
    database_name = str(who[0])
    current_user = str(who[1])

    host: str | None = None
    user: str | None = current_user
    settings = get_settings()
    configured_database: str | None = None
    if settings.database_url is not None:
        parsed = make_url(settings.database_url.get_secret_value())
        host = parsed.host
        configured_database = parsed.database
        if parsed.username:
            user = parsed.username
    else:
        bind = db.get_bind()
        try:
            parsed = make_url(str(bind.url.render_as_string(hide_password=False)))  # type: ignore[attr-defined]
            host = parsed.host
            configured_database = parsed.database
            if parsed.username:
                user = parsed.username
        except Exception:  # noqa: BLE001 - host is optional display metadata
            host = None

    assert_destination_allows_operatorhub_import(
        live_database=database_name,
        configured_database=configured_database,
        environment=settings.environment,
    )

    return {
        "database": database_name,
        "host": host,
        "user": user,
    }


def _prod_department(db: Session) -> Department:
    prod = db.scalar(select(Department).where(Department.code == PROD_CODE))
    if prod is None or not prod.active:
        raise OperatorHubImportError(
            "prod_department_missing",
            "Active Production (PROD) department is required before OperatorHub import.",
            status_code=503,
        )
    return prod


def _register_index(
    db: Session, *, department_id: int
) -> dict[str, ControlledDocument]:
    rows = db.scalars(
        select(ControlledDocument)
        .options(joinedload(ControlledDocument.department))
        .where(
            ControlledDocument.department_id == department_id,
            ControlledDocument.document_type == DOCUMENT_TYPE,
        )
    ).all()
    return {row.document_number_key: row for row in rows}


def _source_index(db: Session) -> dict[str, ControlledDocument]:
    rows = db.scalars(
        select(ControlledDocument).where(ControlledDocument.source == "operatorhub")
    ).all()
    out: dict[str, ControlledDocument] = {}
    for row in rows:
        if row.source_id:
            out[row.source_id] = row
    return out


def _preview_number_key(number: str) -> tuple[str, list[ImportWarningOut], list[str]]:
    """Map source document number for matching without raising on malformed values.

    Preserves the original source string for the caller. Never truncates or rewrites
    the number. Oversized / missing values become row exceptions, not hard failures.
    """
    warnings: list[ImportWarningOut] = []
    exception_types: list[str] = []
    if not number:
        warnings.append(
            ImportWarningOut(
                code="missing_document_number",
                message="Document number is missing.",
            )
        )
        exception_types.append("missing_document_number")
        return "", warnings, exception_types

    if len(number) > MAX_DOCUMENT_NUMBER:
        warnings.append(
            ImportWarningOut(
                code="document_number_too_long",
                message=(
                    f"Document number exceeds {MAX_DOCUMENT_NUMBER} characters "
                    "and cannot be imported as-is."
                ),
            )
        )
        exception_types.append("document_number_too_long")
        return "", warnings, exception_types

    try:
        return normalize_document_number_key(number), warnings, exception_types
    except DocumentRuleError as error:
        warnings.append(ImportWarningOut(code=error.error, message=error.message))
        exception_types.append(error.error)
        return "", warnings, exception_types


def _preview_row_rule_failure(
    sop: OperatorHubSopRow,
    *,
    excel_row: int,
    prod: Department,
    error: DocumentRuleError,
) -> OperatorHubPreviewRowOut:
    """Convert an unexpected DocumentRuleError into a manual-review preview row."""
    number = (sop.number or "").strip() or None
    return OperatorHubPreviewRowOut(
        excel_row=excel_row,
        source_id=sop.source_id,
        sop_uuid=sop.id,
        disposition="manual_review",
        document_number=number,
        title=sop.title,
        revision=sop.revision,
        document_type=DOCUMENT_TYPE,
        department_id=prod.id,
        department_code=prod.code,
        department_name=prod.name,
        review_frequency_days=sop.review_frequency_days,
        review_frequency_unit="days",
        due_next=sop.due_next,
        sharepoint_url=sop.sharepoint_url,
        status=_map_status(sop),
        notes=_plant_area_notes(sop),
        plant_area_codes=list(sop.plant_area_codes),
        matched_document_id=None,
        match_via=None,
        matches_register=False,
        warnings=[ImportWarningOut(code=error.error, message=error.message)],
        exception_types=[error.error],
        resolution_status="unresolved",
        import_ready=False,
        resolution_reason=None,
    )


def _preview_row(
    sop: OperatorHubSopRow,
    *,
    excel_row: int,
    prod: Department,
    register: dict[str, ControlledDocument],
    by_source: dict[str, ControlledDocument],
    resolution: OperatorHubRowResolution | None,
) -> OperatorHubPreviewRowOut:
    warnings: list[ImportWarningOut] = []
    exception_types: list[str] = []
    # Preserve the original OperatorHub number exactly; never truncate or rewrite.
    number = sop.number.strip()
    number_key, number_warnings, number_exceptions = _preview_number_key(number)
    warnings.extend(number_warnings)
    exception_types.extend(number_exceptions)

    title = sop.title
    if resolution and resolution.title and resolution.title.strip():
        title = resolution.title.strip()

    status = _map_status(sop)
    if resolution and resolution.status:
        status = resolution.status.strip().casefold()

    due_next = sop.due_next
    if resolution and resolution.confirm_schedule and resolution.due_next is not None:
        due_next = resolution.due_next

    frequency = sop.review_frequency_days
    if resolution and resolution.confirm_frequency and resolution.review_frequency_days:
        frequency = resolution.review_frequency_days

    sharepoint = sop.sharepoint_url
    if resolution and resolution.sharepoint_url is not None:
        sharepoint = resolution.sharepoint_url.strip() or None

    if not title:
        warnings.append(
            ImportWarningOut(code="missing_title", message="Title is missing.")
        )
        exception_types.append("missing_title")
    if not sop.revision:
        warnings.append(
            ImportWarningOut(
                code="missing_revision",
                message="Revision missing; will import as Not Verified.",
            )
        )
        exception_types.append("missing_revision")
    if frequency is None or frequency < 1:
        warnings.append(
            ImportWarningOut(
                code="missing_review_frequency",
                message="Review frequency is missing.",
            )
        )
        exception_types.append("missing_review_frequency")
    if due_next is None:
        warnings.append(
            ImportWarningOut(code="missing_due_next", message="Next due date is missing.")
        )
        exception_types.append("missing_due_next")
    if not sharepoint:
        warnings.append(
            ImportWarningOut(
                code="missing_sharepoint_url", message="SharePoint link is missing."
            )
        )
        exception_types.append("missing_sharepoint_url")
    elif len(sharepoint) > MAX_SHAREPOINT_URL:
        warnings.append(
            ImportWarningOut(
                code="sharepoint_url_too_long",
                message=(
                    f"SharePoint link exceeds {MAX_SHAREPOINT_URL} characters "
                    "and cannot be imported as-is."
                ),
            )
        )
        exception_types.append("sharepoint_url_too_long")
    elif not sharepoint_url_is_https(sharepoint):
        warnings.append(
            ImportWarningOut(
                code="sharepoint_url_not_https",
                message="SharePoint link must be HTTPS.",
            )
        )
        exception_types.append("sharepoint_url_not_https")
    if number and (
        NUMBER_ANOMALY_RE.search(number) or len(number) > 80
    ):
        warnings.append(
            ImportWarningOut(
                code="unusual_document_number",
                message="Document number looks unusual (URL/filename/oversized).",
            )
        )
        exception_types.append("unusual_document_number")
    if not sop.plant_area_codes:
        warnings.append(
            ImportWarningOut(
                code="missing_plant_area",
                message="No OperatorHub plant-area codes on this SOP.",
            )
        )
        exception_types.append("missing_plant_area")

    matched = by_source.get(sop.source_id)
    match_via = "source_id" if matched else None
    if matched is None and number_key:
        matched = register.get(number_key)
        if matched is not None:
            match_via = "document_number"
            if matched.source == "operatorhub" and matched.source_id != sop.source_id:
                warnings.append(
                    ImportWarningOut(
                        code="document_number_conflict",
                        message="Document number already exists with a different OperatorHub UUID.",
                    )
                )
                exception_types.append("document_number_conflict")
            elif matched.source != "operatorhub":
                warnings.append(
                    ImportWarningOut(
                        code="document_number_conflict",
                        message="Document number already exists from another Document Control source.",
                    )
                )
                exception_types.append("document_number_conflict")

    # Hard blocks that keep the row out of execute until fixed (or acknowledged where allowed).
    # document_number_too_long / missing_document_number are never acknowledgeable: create would fail.
    blocking = {
        "missing_title",
        "missing_document_number",
        "document_number_too_long",
        "missing_review_frequency",
        "sharepoint_url_not_https",
        "sharepoint_url_too_long",
        "unusual_document_number",
        "document_number_conflict",
    }
    unresolved_blocking = [code for code in exception_types if code in blocking]
    # Resolutions can clear title/frequency/schedule/url/status.
    if resolution:
        if resolution.title and "missing_title" in unresolved_blocking and title:
            unresolved_blocking = [c for c in unresolved_blocking if c != "missing_title"]
        if (
            resolution.confirm_frequency
            and resolution.review_frequency_days
            and "missing_review_frequency" in unresolved_blocking
        ):
            unresolved_blocking = [
                c for c in unresolved_blocking if c != "missing_review_frequency"
            ]
        if resolution.acknowledge_unusual_number:
            # Unusual (URL/filename) may be acknowledged; oversized (>100) stays blocked.
            unresolved_blocking = [
                c for c in unresolved_blocking if c != "unusual_document_number"
            ]
        if resolution.acknowledge_number_conflict:
            unresolved_blocking = [
                c for c in unresolved_blocking if c != "document_number_conflict"
            ]

    if unresolved_blocking:
        disposition = "manual_review"
        resolution_status = "unresolved"
        import_ready = False
    elif matched is not None:
        disposition = "potential_update"
        resolution_status = "resolved" if resolution else "clear"
        import_ready = True
    else:
        disposition = "new_document"
        resolution_status = "resolved" if resolution else "clear"
        import_ready = True

    notes = _plant_area_notes(sop)
    return OperatorHubPreviewRowOut(
        excel_row=excel_row,
        source_id=sop.source_id,
        sop_uuid=sop.id,
        disposition=disposition,  # type: ignore[arg-type]
        document_number=number or None,
        title=title,
        revision=sop.revision,
        document_type=DOCUMENT_TYPE,
        department_id=prod.id,
        department_code=prod.code,
        department_name=prod.name,
        review_frequency_days=frequency,
        review_frequency_unit="days",
        due_next=due_next,
        sharepoint_url=sharepoint,
        status=status,
        notes=notes,
        plant_area_codes=list(sop.plant_area_codes),
        matched_document_id=matched.id if matched else None,
        match_via=match_via,
        matches_register=matched is not None,
        warnings=warnings,
        exception_types=exception_types,
        resolution_status=resolution_status,  # type: ignore[arg-type]
        import_ready=import_ready,
        resolution_reason=resolution.reason if resolution else None,
    )


def _map_status(sop: OperatorHubSopRow) -> str:
    if sop.is_archived:
        return "archived"
    if not sop.is_active:
        return "inactive"
    return "active"


def _plant_area_notes(sop: OperatorHubSopRow) -> str | None:
    parts: list[str] = []
    if sop.plant_area_codes:
        parts.append("Plant areas: " + ", ".join(sop.plant_area_codes))
    if sop.imported_area:
        parts.append(f"Imported area: {sop.imported_area}")
    if sop.job_position:
        parts.append(f"Job position: {sop.job_position}")
    parts.append(f"OperatorHub UUID: {sop.id}")
    return "\n".join(parts)


def _summary(rows: list[OperatorHubPreviewRowOut]) -> OperatorHubPreviewSummaryOut:
    return OperatorHubPreviewSummaryOut(
        total_rows=len(rows),
        import_ready_records=sum(1 for row in rows if row.import_ready),
        attention_records=sum(1 for row in rows if not row.import_ready),
        new_documents=sum(1 for row in rows if row.disposition == "new_document"),
        potential_updates=sum(1 for row in rows if row.disposition == "potential_update"),
        manual_review=sum(1 for row in rows if row.disposition == "manual_review"),
        missing_revision=sum(
            1 for row in rows if "missing_revision" in row.exception_types
        ),
        missing_title=sum(1 for row in rows if "missing_title" in row.exception_types),
        missing_due_next=sum(
            1 for row in rows if "missing_due_next" in row.exception_types
        ),
        missing_sharepoint_url=sum(
            1 for row in rows if "missing_sharepoint_url" in row.exception_types
        ),
        unusual_document_numbers=sum(
            1
            for row in rows
            if "unusual_document_number" in row.exception_types
            or "document_number_too_long" in row.exception_types
        ),
        duplicate_conflicts=sum(
            1 for row in rows if "document_number_conflict" in row.exception_types
        ),
    )


def _extract_digest(sops: list[OperatorHubSopRow]) -> str:
    payload = [
        {
            "id": sop.id,
            "number": sop.number,
            "title": sop.title,
            "revision": sop.revision,
            "review_frequency_days": sop.review_frequency_days,
            "due_next": sop.due_next.isoformat() if sop.due_next else None,
            "sharepoint_url": sop.sharepoint_url,
            "is_active": sop.is_active,
            "is_archived": sop.is_archived,
            "plant_area_codes": list(sop.plant_area_codes),
        }
        for sop in sops
    ]
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _options_payload(resolutions: dict[str, OperatorHubRowResolution]) -> dict[str, Any]:
    return {
        "connector": "operatorhub",
        "row_resolutions": {
            key: value.model_dump(mode="json") for key, value in sorted(resolutions.items())
        },
    }


def _fingerprint(
    source_sha256: str,
    resolutions: dict[str, OperatorHubRowResolution],
    rows: list[OperatorHubPreviewRowOut],
) -> str:
    payload = {
        "source_sha256": source_sha256,
        "options": _options_payload(resolutions),
        "rows": [
            {
                "source_id": row.source_id,
                "excel_row": row.excel_row,
                "disposition": row.disposition,
                "document_number": row.document_number,
                "title": row.title,
                "revision": row.revision,
                "review_frequency_days": row.review_frequency_days,
                "due_next": row.due_next.isoformat() if row.due_next else None,
                "sharepoint_url": row.sharepoint_url,
                "status": row.status,
                "matched_document_id": row.matched_document_id,
            }
            for row in rows
        ],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _normalize_approved_ids(values: list[str]) -> list[str]:
    if not values:
        raise OperatorHubImportError(
            "approved_rows_required",
            "Select at least one import-ready SOP to approve.",
        )
    unique: list[str] = []
    seen: set[str] = set()
    for value in values:
        sid = value.strip()
        if not sid.startswith("operatorhub:"):
            # Allow raw UUID for convenience.
            sid = source_id_for_uuid(sid)
        if sid in seen:
            continue
        seen.add(sid)
        unique.append(sid)
    return unique


def _selected_rows(
    preview: OperatorHubPreviewOut, approved: list[str]
) -> list[OperatorHubPreviewRowOut]:
    by_id = {row.source_id: row for row in preview.rows}
    selected: list[OperatorHubPreviewRowOut] = []
    missing: list[str] = []
    for source_id in approved:
        row = by_id.get(source_id)
        if row is None:
            missing.append(source_id)
            continue
        selected.append(row)
    if missing:
        raise OperatorHubImportError(
            "approved_rows_invalid",
            "One or more approved SOPs are not present in the current extract.",
        )
    return selected


def _assert_rows_importable(rows: list[OperatorHubPreviewRowOut]) -> None:
    for row in rows:
        if not row.import_ready or row.disposition not in {
            "new_document",
            "potential_update",
        }:
            raise OperatorHubImportError(
                "rows_not_importable",
                f"SOP {row.document_number or row.source_id} is not import-ready.",
            )


def _approval_summary(
    preview: OperatorHubPreviewOut, approved: list[str]
) -> ImportApprovalSummaryOut:
    approved_set = set(approved)
    selected = [row for row in preview.rows if row.source_id in approved_set]
    return ImportApprovalSummaryOut(
        total_rows=preview.summary.total_rows,
        new_documents=preview.summary.new_documents,
        existing_documents=preview.summary.potential_updates,
        potential_updates=preview.summary.potential_updates,
        excluded_records=preview.summary.total_rows - len(selected),
        duplicate_records=preview.summary.duplicate_conflicts,
        import_ready_records=preview.summary.import_ready_records,
        approved_creates=sum(1 for row in selected if row.disposition == "new_document"),
        approved_updates=sum(
            1 for row in selected if row.disposition == "potential_update"
        ),
        requires_attention=preview.summary.attention_records,
    )


def _create_row(db: Session, row: OperatorHubPreviewRowOut, *, actor: Actor):
    url = None
    if row.sharepoint_url:
        url = validate_sharepoint_url(row.sharepoint_url)
    # archived requires archived_at; create active/inactive then archive when needed.
    initial_status = "inactive" if row.status == "inactive" else "active"
    created = create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=row.document_number or "",
            title=row.title or "",
            department_id=row.department_id or 0,
            document_type=DOCUMENT_TYPE,
            classification_id=None,
            revision=row.revision,
            revision_effective_date=None,
            review_frequency_days=row.review_frequency_days or 365,
            review_frequency_unit="days",
            due_next=row.due_next,
            last_completed_on=None,
            document_owner=DEFAULT_OWNER,
            sharepoint_url=url,
            notes=row.notes,
            status=initial_status,
            source="operatorhub",
            source_id=row.source_id,
            requires_secondary_approval=False,
        ),
        actor,
    )
    if row.status == "archived":
        created = archive_controlled_document(
            db,
            created.id,
            ControlledDocumentArchive(
                version=created.version,
                reason="Archived in OperatorHub at import time.",
            ),
            actor,
        )
    return created


def _update_row(db: Session, row: OperatorHubPreviewRowOut, *, actor: Actor):
    document_id = row.matched_document_id
    if document_id is None:
        raise DocumentNotFoundError()
    current = db.scalar(
        select(ControlledDocument)
        .where(ControlledDocument.id == document_id)
        .with_for_update()
    )
    if current is None:
        raise DocumentNotFoundError()

    # Preserve historical review fields: last_completed_on untouched.
    schedule_reason = None
    if row.due_next != current.due_next:
        schedule_reason = SCHEDULE_CHANGE_REASON

    url = current.sharepoint_url
    if row.sharepoint_url:
        url = validate_sharepoint_url(row.sharepoint_url)

    # Never invent revision: keep existing if source still blank.
    revision = row.revision if row.revision else current.revision

    return update_controlled_document(
        db,
        current.id,
        ControlledDocumentUpdate(
            version=current.version,
            document_number=row.document_number or current.document_number,
            title=row.title or current.title,
            department_id=row.department_id or current.department_id,
            document_type=DOCUMENT_TYPE,
            classification_id=current.classification_id,
            revision=revision,
            revision_effective_date=current.revision_effective_date,
            review_frequency_days=row.review_frequency_days
            or current.review_frequency_days,
            review_frequency_unit="days",
            due_next=row.due_next,
            last_completed_on=current.last_completed_on,
            document_owner=current.document_owner or DEFAULT_OWNER,
            sharepoint_url=url,
            notes=row.notes if row.notes is not None else current.notes,
            status=row.status or current.status,
            requires_secondary_approval=current.requires_secondary_approval,
            schedule_change_reason=schedule_reason,
        ),
        actor,
    )


def _run_row(
    *,
    run_id: uuid.UUID,
    row: OperatorHubPreviewRowOut,
    outcome: str,
    document_id: int | None,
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
        document_id=document_id,
        document_number=row.document_number,
        title=row.title,
        matched_document_id=row.matched_document_id,
        original_source_document_number=row.document_number,
        message=message,
        lineage_json={
            "connector": "operatorhub",
            "source_id": row.source_id,
            "sop_uuid": row.sop_uuid,
            "approval_id": str(approval.id),
            "imported_at": imported_at.isoformat(),
            "importing_user": importing_user,
            "match_via": row.match_via,
        },
    )


def _advisory_lock(db: Session) -> None:
    locked = db.execute(
        text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": ADVISORY_LOCK_KEY}
    ).scalar()
    if not locked:
        raise OperatorHubImportError(
            "import_in_progress",
            "Another OperatorHub import is already running.",
            status_code=409,
        )


def _locked_approval(db: Session, approval_id: uuid.UUID) -> DocumentImportApproval:
    approval = db.scalar(
        select(DocumentImportApproval)
        .where(DocumentImportApproval.id == approval_id)
        .with_for_update()
    )
    if approval is None:
        raise OperatorHubImportError(
            "approval_not_found", "No such import approval.", status_code=404
        )
    if approval.source_file_name != SOURCE_FILE_NAME:
        raise OperatorHubImportError(
            "approval_invalid",
            "This approval is not an OperatorHub SOP approval.",
            status_code=409,
        )
    return approval


def _assert_approval_usable(approval: DocumentImportApproval, now: dt.datetime) -> None:
    if approval.status != "pending":
        raise OperatorHubImportError(
            "approval_invalid",
            "This import approval is no longer valid.",
            status_code=409,
        )
    if approval.expires_at <= now:
        approval.status = "expired"
        raise OperatorHubImportError(
            "approval_expired",
            "This import approval expired. Preview and approve again.",
            status_code=409,
        )
