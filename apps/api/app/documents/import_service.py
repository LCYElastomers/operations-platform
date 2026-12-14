"""Controlled Document Control workbook import (DOCCTRL-065C).

Approve → revalidate → execute inside one database transaction. Workbook bytes
are never stored; only hashes, options, counts, and per-row lineage persist.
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

from app.documents import import_preview
from app.documents.models import (
    ControlledDocument,
    DocumentImportApproval,
    DocumentImportRun,
    DocumentImportRunRow,
)
from app.documents.register_service import (
    DocumentConflictError,
    DocumentNotFoundError,
    DocumentRuleError,
    create_controlled_document,
    mark_document_metadata_needs_verification,
    update_controlled_document,
)
from app.documents.schemas import (
    ControlledDocumentCreate,
    ControlledDocumentOut,
    ControlledDocumentUpdate,
    ImportApprovalCreateIn,
    ImportApprovalOut,
    ImportApprovalSummaryOut,
    ImportExecuteIn,
    ImportPreviewOptions,
    ImportPreviewOut,
    ImportPreviewRowOut,
    ImportRunDetailOut,
    ImportRunListOut,
    ImportRunOut,
    ImportRunRowOut,
    ImportUploadIn,
)
from app.documents.service import Actor

APPROVAL_TTL = dt.timedelta(hours=1)
SCHEDULE_CHANGE_REASON = "Document Control spreadsheet import"
ADVISORY_LOCK_KEY = 0xD0CC_065C
SOURCE_LABEL = "Excel workbook"


class ImportServiceError(ValueError):
    def __init__(self, error: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.status_code = status_code


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def create_approval(
    db: Session,
    body: ImportApprovalCreateIn,
    *,
    content: bytes,
    options: ImportPreviewOptions,
    actor: Actor,
) -> ImportApprovalOut:
    preview = _preview(db, content, options)
    approved = _normalize_approved_rows(body.approved_excel_rows)
    selected = _selected_rows(preview, approved)
    _assert_rows_importable(selected)
    digest = sha256_bytes(content)
    fingerprint = _fingerprint(digest, options, selected)
    summary = _approval_summary(preview, approved)
    now = actor.now
    approval = DocumentImportApproval(
        id=uuid.uuid4(),
        source_file_name=_file_name(body.file_name),
        source_sha256=digest,
        source_worksheet=preview.sheet_name,
        options_json=_options_payload(options),
        fingerprint_sha256=fingerprint,
        approved_excel_rows=approved,
        summary_json=summary.model_dump(mode="json"),
        status="pending",
        created_by=actor.actor_id,
        created_at=now,
        expires_at=now + APPROVAL_TTL,
        used_at=None,
        import_run_id=None,
    )
    db.add(approval)
    db.flush()
    return _approval_out(approval)


def execute_import(
    db: Session,
    approval_id: uuid.UUID,
    body: ImportExecuteIn,
    *,
    content: bytes,
    options: ImportPreviewOptions,
    actor: Actor,
) -> ImportRunDetailOut:
    """Revalidate the approved workbook and apply approved rows atomically."""
    _advisory_lock(db)
    approval = _locked_approval(db, approval_id)
    _assert_approval_usable(approval, actor.now)

    digest = sha256_bytes(content)
    if digest != approval.source_sha256:
        raise ImportServiceError(
            "approval_stale",
            "The workbook changed after approval. Preview and approve again.",
            status_code=409,
        )
    if _options_payload(options) != approval.options_json:
        raise ImportServiceError(
            "approval_stale",
            "Import mappings or resolutions changed after approval. Preview and approve again.",
            status_code=409,
        )
    if _file_name(body.file_name) != approval.source_file_name:
        raise ImportServiceError(
            "approval_stale",
            "The workbook file name changed after approval. Preview and approve again.",
            status_code=409,
        )

    preview = _preview(db, content, options)
    approved = [int(value) for value in approval.approved_excel_rows]
    selected = _selected_rows(preview, approved)
    _assert_rows_importable(selected)
    fingerprint = _fingerprint(digest, options, selected)
    if fingerprint != approval.fingerprint_sha256:
        raise ImportServiceError(
            "approval_stale",
            "Import-ready rows changed after approval. Preview and approve again.",
            status_code=409,
        )

    run_id = uuid.uuid4()
    started = actor.now
    change_set_id = uuid.uuid4()
    row_results: list[DocumentImportRunRow] = []
    created = 0
    updated = 0
    skipped = 0
    rejected = 0
    messages: list[dict[str, str]] = []

    nested = db.begin_nested()
    try:
        for row in preview.rows:
            if row.excel_row not in approved:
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
                document = _create_row(db, row, actor=actor, run_id=run_id)
                created += 1
                row_results.append(
                    _run_row(
                        run_id=run_id,
                        row=row,
                        outcome="created",
                        document_id=document.id,
                        message="Document created.",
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
                        message="Document updated.",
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
            source_worksheet=preview.sheet_name,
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
    ) as error:
        nested.rollback()
        finished = dt.datetime.now(dt.UTC)
        message = _failure_message(error)
        messages.append({"error": getattr(error, "error", "import_failed"), "message": message})
        failed = DocumentImportRun(
            run_id=run_id,
            approval_id=approval.id,
            source_file_name=approval.source_file_name,
            source_sha256=approval.source_sha256,
            source_worksheet=preview.sheet_name,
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
        raise ImportServiceError("import_failed", message, status_code=409) from error

    return get_import_run(db, run_id)


def list_import_runs(db: Session, *, limit: int = 50) -> ImportRunListOut:
    rows = db.scalars(
        select(DocumentImportRun)
        .order_by(DocumentImportRun.started_at.desc(), DocumentImportRun.id.desc())
        .limit(limit)
    ).all()
    return ImportRunListOut(items=[_run_out(row) for row in rows])


def get_import_run(db: Session, run_id: uuid.UUID) -> ImportRunDetailOut:
    run = db.scalar(select(DocumentImportRun).where(DocumentImportRun.run_id == run_id))
    if run is None:
        raise ImportServiceError("import_run_not_found", "No such import run.", status_code=404)
    rows = db.scalars(
        select(DocumentImportRunRow)
        .where(DocumentImportRunRow.run_id == run_id)
        .order_by(DocumentImportRunRow.excel_row)
    ).all()
    return ImportRunDetailOut(
        **_run_out(run).model_dump(),
        rows=[_row_out(row) for row in rows],
    )


def _preview(
    db: Session, content: bytes, options: ImportPreviewOptions
) -> ImportPreviewOut:
    departments, classifications, register = import_preview.load_catalog(db)
    return import_preview.preview_workbook(
        content,
        departments=departments,
        classifications=classifications,
        register=register,
        options=options,
    )


def _normalize_approved_rows(values: list[int]) -> list[int]:
    if not values:
        raise ImportServiceError(
            "approved_rows_required",
            "Select at least one import-ready row to approve.",
        )
    unique = sorted({int(value) for value in values})
    if any(value < 1 for value in unique):
        raise ImportServiceError(
            "approved_rows_invalid",
            "Approved Excel row numbers must be positive.",
        )
    return unique


def _selected_rows(
    preview: ImportPreviewOut, approved: list[int]
) -> list[ImportPreviewRowOut]:
    by_row = {row.excel_row: row for row in preview.rows}
    missing = [row for row in approved if row not in by_row]
    if missing:
        raise ImportServiceError(
            "approved_rows_missing",
            "One or more approved rows are not present in the workbook preview.",
        )
    return [by_row[row] for row in approved]


def _assert_rows_importable(rows: list[ImportPreviewRowOut]) -> None:
    for row in rows:
        if not row.import_ready:
            raise ImportServiceError(
                "row_not_import_ready",
                f"Excel row {row.excel_row} is not import-ready.",
            )
        if row.disposition not in {"new_document", "potential_update"}:
            raise ImportServiceError(
                "row_not_importable",
                f"Excel row {row.excel_row} cannot be imported ({row.disposition}).",
            )
        if row.disposition == "potential_update" and row.matched_document_id is None:
            raise ImportServiceError(
                "row_missing_match",
                f"Excel row {row.excel_row} is marked for update but has no matched document.",
            )
        if row.department_id is None or not row.document_number or not row.title:
            raise ImportServiceError(
                "row_incomplete",
                f"Excel row {row.excel_row} is missing required mapped fields.",
            )
        if row.review_frequency_days is None:
            # Exception-approved rows may omit frequency; they must carry Needs Verification.
            if not row.needs_metadata_verification and not row.metadata_issues:
                raise ImportServiceError(
                    "row_incomplete",
                    f"Excel row {row.excel_row} is missing review frequency.",
                )
        elif not row.review_frequency_unit:
            raise ImportServiceError(
                "row_incomplete",
                f"Excel row {row.excel_row} is missing review frequency unit.",
            )
        if not row.revision or not row.owner or not row.document_type or not row.status:
            raise ImportServiceError(
                "row_incomplete",
                f"Excel row {row.excel_row} is missing revision, owner, type, or status.",
            )


def _approval_summary(
    preview: ImportPreviewOut, approved: list[int]
) -> ImportApprovalSummaryOut:
    approved_set = set(approved)
    new_documents = 0
    existing_documents = 0
    potential_updates = 0
    excluded_records = 0
    duplicate_records = 0
    approved_creates = 0
    approved_updates = 0
    for row in preview.rows:
        if row.disposition == "new_document":
            new_documents += 1
        elif row.disposition == "potential_update":
            potential_updates += 1
            existing_documents += 1
        elif row.disposition == "duplicate_in_workbook":
            duplicate_records += 1
            excluded_records += 1
        else:
            excluded_records += 1
            if row.matches_register:
                existing_documents += 1
        if row.excel_row in approved_set:
            if row.disposition == "new_document":
                approved_creates += 1
            elif row.disposition == "potential_update":
                approved_updates += 1
    return ImportApprovalSummaryOut(
        total_rows=preview.summary.total_rows,
        new_documents=new_documents,
        existing_documents=existing_documents,
        potential_updates=potential_updates,
        excluded_records=excluded_records,
        duplicate_records=duplicate_records,
        import_ready_records=preview.summary.import_ready_records,
        approved_creates=approved_creates,
        approved_updates=approved_updates,
        requires_attention=preview.summary.attention_records,
    )


def _fingerprint(
    digest: str, options: ImportPreviewOptions, rows: list[ImportPreviewRowOut]
) -> str:
    payload = {
        "source_sha256": digest,
        "options": _options_payload(options),
        "rows": [_row_fingerprint(row) for row in rows],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _row_fingerprint(row: ImportPreviewRowOut) -> dict[str, Any]:
    return {
        "excel_row": row.excel_row,
        "disposition": row.disposition,
        "document_number": row.document_number,
        "title": row.title,
        "revision": row.revision,
        "document_type": row.document_type,
        "department_id": row.department_id,
        "classification_id": row.classification_id,
        "owner": row.owner,
        "effective_date": row.effective_date.isoformat() if row.effective_date else None,
        "review_frequency_days": row.review_frequency_days,
        "review_frequency_unit": row.review_frequency_unit,
        "due_next": row.due_next.isoformat() if row.due_next else None,
        "status": row.status,
        "notes": row.notes,
        "matched_document_id": row.matched_document_id,
        "matched_document_notes": row.matched_document_notes,
        "notes_changed": row.notes_changed,
        "import_ready": row.import_ready,
        "resolved_fields": list(row.resolved_fields),
        "resolution_reason": row.resolution_reason,
    }


def _options_payload(options: ImportPreviewOptions) -> dict[str, Any]:
    return options.model_dump(mode="json")


def _file_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise ImportServiceError("file_name_required", "Provide the workbook file name.")
    return name[:200]


def _advisory_lock(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": ADVISORY_LOCK_KEY})


def _locked_approval(db: Session, approval_id: uuid.UUID) -> DocumentImportApproval:
    approval = db.scalar(
        select(DocumentImportApproval)
        .where(DocumentImportApproval.id == approval_id)
        .with_for_update()
    )
    if approval is None:
        raise ImportServiceError(
            "approval_not_found",
            "No such import approval.",
            status_code=404,
        )
    return approval


def _assert_approval_usable(approval: DocumentImportApproval, now: dt.datetime) -> None:
    if approval.status == "used":
        raise ImportServiceError(
            "approval_used",
            "This import approval was already used.",
            status_code=409,
        )
    if approval.status in {"expired", "invalidated"}:
        raise ImportServiceError(
            "approval_invalid",
            "This import approval is no longer valid.",
            status_code=409,
        )
    if approval.status != "pending":
        raise ImportServiceError(
            "approval_invalid",
            "This import approval is no longer valid.",
            status_code=409,
        )
    if approval.expires_at <= now:
        approval.status = "expired"
        raise ImportServiceError(
            "approval_expired",
            "This import approval expired. Preview and approve again.",
            status_code=409,
        )


def _create_row(
    db: Session, row: ImportPreviewRowOut, *, actor: Actor, run_id: uuid.UUID
) -> ControlledDocumentOut:
    source_id = f"import:{run_id}:{row.excel_row}"[:200]
    metadata_issues = list(row.metadata_issues or [])
    needs_verification = bool(row.needs_metadata_verification or metadata_issues)
    created = create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=row.document_number or "",
            title=row.title or "",
            department_id=row.department_id or 0,
            document_type=row.document_type or "sop",
            classification_id=row.classification_id,
            revision=(row.revision.strip() if row.revision and row.revision.strip() else None),
            revision_effective_date=row.effective_date,
            # Do not invent a frequency when the workbook left it missing/ambiguous.
            review_frequency_days=row.review_frequency_days,
            review_frequency_unit=row.review_frequency_unit or "days",  # type: ignore[arg-type]
            due_next=row.due_next,
            last_completed_on=None,
            document_owner=row.owner or "",
            sharepoint_url=None,
            notes=row.notes,
            status=row.status or "active",
            source="spreadsheet",
            source_id=source_id,
            metadata_verification_status=(
                "needs_verification" if needs_verification else "verified"
            ),
            metadata_issues=metadata_issues if needs_verification else [],
            requires_secondary_approval=False,
        ),
        actor,
    )
    return created


def _update_row(
    db: Session, row: ImportPreviewRowOut, *, actor: Actor
) -> ControlledDocumentOut:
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
    schedule_reason = None
    if row.due_next != current.due_next:
        schedule_reason = SCHEDULE_CHANGE_REASON
    # Empty workbook notes leave existing notes unchanged (never silent overwrite).
    notes = current.notes if row.notes is None else row.notes
    metadata_issues = list(row.metadata_issues or [])
    needs_verification = bool(row.needs_metadata_verification or metadata_issues)
    # Preserve an explicit null frequency from exception-approved rows; otherwise
    # keep the register value when the workbook did not supply one.
    if row.review_frequency_days is not None:
        frequency_days = row.review_frequency_days
    elif needs_verification and "missing_frequency" in metadata_issues:
        frequency_days = None
    elif needs_verification and "frequency_confirmation_required" in metadata_issues:
        frequency_days = None
    elif needs_verification and "unrecognized_frequency" in metadata_issues:
        frequency_days = None
    else:
        frequency_days = current.review_frequency_days
    updated = update_controlled_document(
        db,
        current.id,
        ControlledDocumentUpdate(
            version=current.version,
            document_number=row.document_number or current.document_number,
            title=row.title or current.title,
            department_id=row.department_id or current.department_id,
            document_type=row.document_type or current.document_type,
            classification_id=row.classification_id,
            revision=(
                row.revision.strip()
                if row.revision and row.revision.strip()
                else current.revision
            ),
            revision_effective_date=row.effective_date,
            review_frequency_days=frequency_days,
            review_frequency_unit=(
                row.review_frequency_unit or current.review_frequency_unit  # type: ignore[arg-type]
            ),
            due_next=row.due_next,
            last_completed_on=current.last_completed_on,
            document_owner=row.owner or current.document_owner,
            sharepoint_url=current.sharepoint_url,
            notes=notes,
            status=row.status or current.status,
            requires_secondary_approval=current.requires_secondary_approval,
            schedule_change_reason=schedule_reason,
            confirm_metadata_verification=False,
        ),
        actor,
    )
    if needs_verification:
        return mark_document_metadata_needs_verification(
            db, current.id, metadata_issues=metadata_issues, actor=actor
        )
    return updated


def _run_row(
    *,
    run_id: uuid.UUID,
    row: ImportPreviewRowOut,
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
            "source": SOURCE_LABEL,
            "source_filename": approval.source_file_name,
            "source_worksheet": approval.source_worksheet,
            "excel_row": row.excel_row,
            "import_batch_id": str(run_id),
            "import_timestamp": imported_at.isoformat(),
            "importing_user": importing_user,
            "original_source_document_number": row.document_number,
            "notes": row.notes,
            "matched_document_notes": row.matched_document_notes,
            "notes_changed": row.notes_changed,
        },
    )


def _failure_message(error: Exception) -> str:
    if isinstance(error, DocumentRuleError):
        return error.message
    if isinstance(error, DocumentConflictError):
        return "A document changed during import. Retry the import."
    if isinstance(error, DocumentNotFoundError):
        return "A matched document was removed before import completed."
    if isinstance(error, IntegrityError):
        return "A database constraint prevented the import. No documents were changed."
    return "The import failed."


def _approval_out(approval: DocumentImportApproval) -> ImportApprovalOut:
    summary = ImportApprovalSummaryOut.model_validate(approval.summary_json)
    return ImportApprovalOut(
        approval_id=approval.id,
        status=approval.status,  # type: ignore[arg-type]
        source_file_name=approval.source_file_name,
        source_sha256=approval.source_sha256,
        source_worksheet=approval.source_worksheet,
        expires_at=approval.expires_at,
        approved_excel_rows=[int(value) for value in approval.approved_excel_rows],
        summary=summary,
    )


def _run_out(run: DocumentImportRun) -> ImportRunOut:
    return ImportRunOut(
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
    )


def _row_out(row: DocumentImportRunRow) -> ImportRunRowOut:
    return ImportRunRowOut(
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


def build_options_from_upload(body: ImportUploadIn) -> ImportPreviewOptions:
    return ImportPreviewOptions(
        column_mapping=body.column_mapping,
        department_overrides=body.department_overrides,
        classification_overrides=body.classification_overrides,
        row_resolutions=body.row_resolutions,
    )
