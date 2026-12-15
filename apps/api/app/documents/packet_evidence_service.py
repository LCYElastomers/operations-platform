"""SOP upload + complete Production packet assembly (filesystem evidence).

Metadata is stored in PostgreSQL; binary SOP copies and converted PDFs live under
``DOCUMENTS_EVIDENCE_DIR``. Forms always use ``render_production_forms_export``.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.recorder import AuditChange, record_changes
from app.core.authorization import UserPrincipal
from app.core.config import Settings, get_settings
from app.documents.models import DocumentReview, DocumentReviewRound, ReviewRoundSopCopy
from app.documents.review_export import render_production_forms_export
from app.documents.schemas import ReviewRoundSopCopyOut
from app.documents.service import Actor

PDF_MAGIC = b"%PDF"
ZIP_MAGIC = b"PK\x03\x04"
UNSAFE_NAME = re.compile(r"[^A-Za-z0-9._\- ]+")
MAX_FILENAME = 255
ENTITY_TYPE = "documents.review_round_sop_copy"


class PacketEvidenceError(Exception):
    def __init__(self, error: str, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.field = field


@dataclass(frozen=True)
class CompletePacketResult:
    body: bytes
    filename: str


def evidence_root(settings: Settings | None = None) -> Path:
    cfg = settings or get_settings()
    raw = cfg.documents_evidence_dir
    if not raw or not raw.strip():
        raise PacketEvidenceError(
            "evidence_dir_unset",
            "SOP upload is unavailable until DOCUMENTS_EVIDENCE_DIR is configured.",
        )
    root = Path(raw).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_filename(name: str) -> str:
    cleaned = UNSAFE_NAME.sub("_", Path(name).name).strip(" ._") or "upload"
    return cleaned[:MAX_FILENAME]


def _detect_kind(filename: str, content: bytes) -> tuple[str, str]:
    lower = filename.lower()
    if lower.endswith(".docm"):
        raise PacketEvidenceError(
            "macro_enabled_rejected",
            "Macro-enabled Word documents (.docm) are not accepted.",
            field="file",
        )
    if lower.endswith(".pdf") or content.startswith(PDF_MAGIC):
        if not content.startswith(PDF_MAGIC):
            raise PacketEvidenceError(
                "invalid_pdf",
                "File extension is .pdf but the contents are not a PDF.",
                field="file",
            )
        if not lower.endswith(".pdf"):
            raise PacketEvidenceError(
                "unsupported_file_type",
                "Only .pdf and .docx uploads are accepted.",
                field="file",
            )
        return "pdf", "application/pdf"
    if lower.endswith(".docx"):
        if not content.startswith(ZIP_MAGIC):
            raise PacketEvidenceError(
                "invalid_docx",
                "File extension is .docx but the contents are not a Word Open XML package.",
                field="file",
            )
        return (
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    raise PacketEvidenceError(
        "unsupported_file_type",
        "Only .pdf and .docx uploads are accepted.",
        field="file",
    )


def _find_libreoffice() -> str | None:
    for candidate in ("soffice", "libreoffice"):
        path = shutil.which(candidate)
        if path:
            return path
    return None


def convert_docx_to_pdf(
    source: Path,
    dest_dir: Path,
    *,
    timeout_seconds: int,
) -> Path:
    soffice = _find_libreoffice()
    if soffice is None:
        raise PacketEvidenceError(
            "docx_conversion_unavailable",
            "LibreOffice is not installed on this host, so .docx cannot be converted.",
            field="file",
        )
    dest_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="docx-convert-") as tmp:
        tmp_path = Path(tmp)
        work = tmp_path / source.name
        shutil.copy2(source, work)
        try:
            subprocess.run(
                [
                    soffice,
                    "--headless",
                    "--nologo",
                    "--nofirststartwizard",
                    "--norestore",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(tmp_path),
                    str(work),
                ],
                check=True,
                timeout=timeout_seconds,
                capture_output=True,
            )
        except subprocess.TimeoutExpired as error:
            raise PacketEvidenceError(
                "docx_conversion_timeout",
                "Converting the Word document to PDF timed out.",
                field="file",
            ) from error
        except subprocess.CalledProcessError as error:
            raise PacketEvidenceError(
                "docx_conversion_failed",
                "LibreOffice could not convert this Word document to PDF.",
                field="file",
            ) from error
        produced = tmp_path / f"{work.stem}.pdf"
        if not produced.is_file() or not produced.read_bytes().startswith(PDF_MAGIC):
            raise PacketEvidenceError(
                "docx_conversion_failed",
                "Conversion finished without a valid PDF output.",
                field="file",
            )
        target = dest_dir / "sop-converted.pdf"
        shutil.copy2(produced, target)
        return target


def get_sop_copy(db: Session, *, round_id: int) -> ReviewRoundSopCopy | None:
    return db.scalar(select(ReviewRoundSopCopy).where(ReviewRoundSopCopy.round_id == round_id))


def sop_copy_out(row: ReviewRoundSopCopy) -> ReviewRoundSopCopyOut:
    ready = row.status == "ready" and (
        row.file_extension == "pdf" or bool(row.converted_pdf_relpath)
    )
    return ReviewRoundSopCopyOut(
        id=row.id,
        review_id=row.review_id,
        round_id=row.round_id,
        original_filename=row.original_filename,
        content_type=row.content_type,
        file_extension=row.file_extension,
        byte_size=row.byte_size,
        user_confirmed_revision=row.user_confirmed_revision,
        status=row.status,
        error_message=row.error_message,
        uploaded_at=row.uploaded_at,
        uploaded_by=row.uploaded_by,
        complete_packet_ready=ready,
    )


def _under_root(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _audit_sop(
    db: Session,
    *,
    actor: Actor,
    action: str,
    row: ReviewRoundSopCopy,
    new_value: dict,
) -> None:
    record_changes(
        db,
        actor_id=actor.actor_id,
        change_set_id=uuid.uuid4(),
        occurred_at=actor.now,
        changes=[
            AuditChange(
                action=action,  # type: ignore[arg-type]
                entity_type=ENTITY_TYPE,
                entity_key=f"reviews/{row.review_id}/rounds/{row.round_id}/sop-copy/{row.id}",
                old_value=None,
                new_value=new_value,
            )
        ],
    )


def upload_sop_copy(
    db: Session,
    *,
    review_id: int,
    round_id: int,
    filename: str,
    content: bytes,
    confirmed_current_copy: bool,
    user_confirmed_revision: str | None,
    actor: Actor,
    settings: Settings | None = None,
) -> ReviewRoundSopCopyOut:
    cfg = settings or get_settings()
    if not confirmed_current_copy:
        raise PacketEvidenceError(
            "confirmation_required",
            "Confirm this is the current SOP copy intended for review.",
            field="confirmedCurrentCopy",
        )
    if len(content) > cfg.documents_sop_upload_max_bytes:
        raise PacketEvidenceError(
            "file_too_large",
            f"Uploads must be {cfg.documents_sop_upload_max_bytes} bytes or smaller.",
            field="file",
        )
    if len(content) == 0:
        raise PacketEvidenceError("empty_file", "The uploaded file is empty.", field="file")

    extension, content_type = _detect_kind(filename, content)
    root = evidence_root(cfg)

    review = db.get(DocumentReview, review_id)
    round_row = db.get(DocumentReviewRound, round_id)
    if review is None or round_row is None or round_row.review_id != review_id:
        raise PacketEvidenceError("round_not_found", "Review round was not found.")
    safe_name = _safe_filename(filename)
    rel_dir = Path("reviews") / str(review_id) / "rounds" / str(round_id)
    abs_dir = (root / rel_dir).resolve()
    if not _under_root(root, abs_dir):
        raise PacketEvidenceError("invalid_path", "Upload path refused.")
    abs_dir.mkdir(parents=True, exist_ok=True)

    storage_name = f"sop-source.{extension}"
    abs_path = (abs_dir / storage_name).resolve()
    if not _under_root(root, abs_path):
        raise PacketEvidenceError("invalid_path", "Upload path refused.")
    abs_path.write_bytes(content)
    relpath = str(rel_dir / storage_name).replace("\\", "/")

    converted_rel: str | None = None
    status = "ready"
    error_message: str | None = None
    if extension == "docx":
        try:
            pdf_path = convert_docx_to_pdf(
                abs_path,
                abs_dir,
                timeout_seconds=cfg.documents_docx_convert_timeout_seconds,
            )
            converted_rel = str(rel_dir / pdf_path.name).replace("\\", "/")
            status = "ready"
        except PacketEvidenceError as error:
            status = "failed"
            error_message = error.message
            # Remove any partial conversion artifact.
            stale = abs_dir / "sop-converted.pdf"
            if stale.is_file():
                stale.unlink(missing_ok=True)

    existing = get_sop_copy(db, round_id=round_id)
    if existing is not None:
        existing.original_filename = safe_name
        existing.content_type = content_type
        existing.file_extension = extension
        existing.byte_size = len(content)
        existing.confirmed_current_copy = True
        existing.user_confirmed_revision = (user_confirmed_revision or "").strip() or None
        existing.storage_relpath = relpath
        existing.converted_pdf_relpath = converted_rel
        existing.status = status
        existing.error_message = error_message
        existing.uploaded_at = actor.now
        existing.uploaded_by = actor.actor_id
        existing.updated_at = actor.now
        existing.updated_by = actor.actor_id
        row = existing
        audit_action = "update"
    else:
        row = ReviewRoundSopCopy(
            review_id=review_id,
            round_id=round_id,
            original_filename=safe_name,
            content_type=content_type,
            file_extension=extension,
            byte_size=len(content),
            confirmed_current_copy=True,
            user_confirmed_revision=(user_confirmed_revision or "").strip() or None,
            storage_relpath=relpath,
            converted_pdf_relpath=converted_rel,
            status=status,
            error_message=error_message,
            uploaded_at=actor.now,
            uploaded_by=actor.actor_id,
            created_at=actor.now,
            created_by=actor.actor_id,
            updated_at=actor.now,
            updated_by=actor.actor_id,
        )
        db.add(row)
        audit_action = "create"
    db.flush()
    _audit_sop(
        db,
        actor=actor,
        action=audit_action,
        row=row,
        new_value={
            "reviewId": review_id,
            "roundId": round_id,
            "filename": safe_name,
            "extension": extension,
            "byteSize": len(content),
            "status": status,
            "completePacketReady": status == "ready"
            and (extension == "pdf" or bool(converted_rel)),
        },
    )
    return sop_copy_out(row)


def _resolve_sop_pdf(root: Path, row: ReviewRoundSopCopy) -> Path:
    if row.file_extension == "pdf":
        path = (root / row.storage_relpath).resolve()
    elif row.converted_pdf_relpath:
        path = (root / row.converted_pdf_relpath).resolve()
    else:
        raise PacketEvidenceError(
            "sop_pdf_missing",
            "A converted SOP PDF is not available for this round.",
        )
    if not _under_root(root, path) or not path.is_file():
        raise PacketEvidenceError("sop_pdf_missing", "Stored SOP PDF could not be read.")
    data = path.read_bytes()
    if not data.startswith(PDF_MAGIC):
        raise PacketEvidenceError("sop_pdf_missing", "Stored SOP PDF could not be read.")
    return path


def render_complete_packet(
    db: Session,
    *,
    review_id: int,
    round_id: int,
    principal: UserPrincipal,
    extra_feedback_pages: int = 0,
    settings: Settings | None = None,
) -> CompletePacketResult:
    """Forms (approved template) then uploaded SOP PDF. ``round_id`` is required."""
    cfg = settings or get_settings()
    row = get_sop_copy(db, round_id=round_id)
    if row is None or row.review_id != review_id or row.status != "ready":
        raise PacketEvidenceError(
            "sop_required",
            "Upload a current SOP PDF or DOCX before generating the complete packet.",
        )
    forms = render_production_forms_export(
        db,
        review_id,
        principal,
        round_id=round_id,
        extra_feedback_pages=extra_feedback_pages,
    )
    root = evidence_root(cfg)
    sop_pdf = _resolve_sop_pdf(root, row)
    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(forms.body)).pages:
        writer.add_page(page)
    for page in PdfReader(str(sop_pdf)).pages:
        writer.add_page(page)
    buffer = io.BytesIO()
    writer.write(buffer)
    body = buffer.getvalue()
    filename = forms.filename.replace("-production-forms", "-complete-packet")
    if not filename.lower().endswith(".pdf"):
        filename = f"{filename}.pdf"
    return CompletePacketResult(body=body, filename=filename)
