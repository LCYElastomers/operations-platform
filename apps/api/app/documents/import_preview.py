"""Preview-only parse of a Document Control workbook.

Reads an ``.xlsx`` file in memory, proposes department and classification
mappings, and compares rows with the register. It does not evaluate spreadsheet
formulas, does not write the database, and does not keep the uploaded file.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.documents.models import ControlledDocument, Department, DocumentClassification
from app.documents.reference import (
    DOCUMENT_PREFIX_MAP,
    DOCUMENT_STATUSES,
    DOCUMENT_TYPES,
    MAX_DOCUMENT_NOTES,
    METADATA_EXCEPTION_CODES,
    NONSTANDARD_DOCUMENT_NUMBERS,
    WORKBOOK_GROUP_DEPARTMENTS,
)
from app.documents.register_service import (
    DocumentRuleError,
    is_nonstandard_document_number,
    normalize_document_number,
    normalize_document_number_key,
    normalize_title_key,
)
from app.documents.review_schedule import advance_by_frequency, format_frequency_label
from app.documents.schemas import (
    ImportCatalogChoice,
    ImportColumnMapping,
    ImportPreviewOptions,
    ImportPreviewOut,
    ImportPreviewRowOut,
    ImportPreviewSummaryOut,
    ImportRowResolution,
    ImportWarningOut,
)

MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_PREVIEW_ROWS = 2_000
MAX_HEADER_SCAN_ROWS = 20
MAX_NOTES_LENGTH = MAX_DOCUMENT_NOTES
_XLSX_MAGIC = b"PK"

CANONICAL_FIELDS = (
    "department",
    "document_number",
    "revision",
    "document_type",
    "title",
    "owner",
    "effective_date",
    "frequency",
    "next_review_date",
    "document_status",
    "notes",
    "classification",
)

HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "department": ("department", "dept"),
    "document_number": ("document number", "document no", "document #", "doc number"),
    "revision": ("revision number", "revision", "rev"),
    "document_type": ("document type", "doc type"),
    "title": ("document name", "title", "document title"),
    "owner": ("owner", "document owner"),
    "effective_date": ("effective date", "revision effective date"),
    "frequency": ("frequency", "review frequency"),
    "next_review_date": ("next review date", "next due date", "due next"),
    "document_status": ("document status",),
    "notes": ("notes", "note", "comments"),
    "classification": ("classification", "document classification"),
}

# Blank / placeholder values that are not approved nonstandard numbers.
_MISSING_NUMBER_PLACEHOLDERS = frozenset({"na", "n.a.", "tbd", "none", "null", "-", "--", "—"})
_FREQUENCY_CONFIRMATION = frozenset(
    {
        "biannually",
        "bi-annually",
        "bi annually",
        "biennially",
        "biennial",
        "semi-annually",
        "semiannually",
        "semi annually",
        "bi-annual",
    }
)
_ANNUAL = frozenset({"annually", "annual", "yearly", "every year", "1 year", "1 years"})
_STATUS_ALIASES = {
    "active": "active",
    "not active": "inactive",
    "inactive": "inactive",
    "draft": "draft",
    "archived": "archived",
}
_DATE_FORMATS = ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%m-%d-%Y", "%d-%b-%Y", "%d %b %Y")
_MISSING_REQUIRED = frozenset(
    {
        "missing_document_number",
        "missing_title",
        "missing_owner",
        "missing_revision",
        "missing_department",
        "missing_document_type",
    }
)
_DEPARTMENT_EXCEPTION = frozenset(
    {
        "unmapped_department",
        "department_ambiguous",
        "mapping_conflict",
        "unknown_prefix",
        "unexpected_maintenance_prefix",
    }
)
_FREQUENCY_EXCEPTION = frozenset(
    {
        "frequency_confirmation_required",
        "unrecognized_frequency",
        "schedule_inconsistent",
        "missing_frequency",
    }
)
_BLOCKING = (
    _MISSING_REQUIRED
    | _DEPARTMENT_EXCEPTION
    | _FREQUENCY_EXCEPTION
    | frozenset(
        {
            "unsupported_document_type",
            "unsupported_status",
            "missing_status",
            "invalid_effective_date",
            "invalid_next_review_date",
            "formula_ignored",
            "department_inactive",
            "classification_inactive",
            "classification_unmapped",
            "classification_ambiguous",
            "value_too_long",
            "multiple_register_matches",
        }
    )
)
_IMPORT_GATE = _BLOCKING | frozenset({"mapping_approval_required"})
# Informational codes kept after resolution so the administrator still sees them.
_PRESERVED_WARNINGS = frozenset({"nonstandard_document_number"})
_EXCEPTION_LABELS: dict[str, str] = {
    "unmapped_department": "Department mapping",
    "department_ambiguous": "Department mapping",
    "missing_department": "Department mapping",
    "mapping_conflict": "Department/prefix conflict",
    "unknown_prefix": "Unknown prefix",
    "unexpected_maintenance_prefix": "Unknown prefix",
    "classification_unmapped": "Classification",
    "classification_ambiguous": "Classification",
    "classification_inactive": "Classification",
    "mapping_approval_required": "Nonstandard number",
    "nonstandard_document_number": "Nonstandard number",
    "frequency_confirmation_required": "Review frequency",
    "unrecognized_frequency": "Review frequency",
    "missing_frequency": "Review frequency",
    "schedule_inconsistent": "Review schedule",
    "invalid_next_review_date": "Review schedule",
    "missing_status": "Document status",
    "unsupported_status": "Document status",
    "duplicate_in_workbook": "Duplicate",
    "multiple_register_matches": "Register match",
}


class ImportPreviewError(ValueError):
    def __init__(self, error: str, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.error = error
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class CatalogDepartment:
    id: int
    code: str
    name: str
    active: bool


@dataclass(frozen=True)
class CatalogClassification:
    id: int
    code: str
    name: str
    active: bool


@dataclass(frozen=True)
class RegisterMatch:
    document_id: int
    department_id: int
    document_type: str
    document_number_key: str
    title_key: str
    notes: str | None = None


@dataclass
class _Parsed:
    excel_row: int
    document_number: str | None
    number_key: str | None
    nonstandard_number: bool
    title: str | None
    revision: str | None
    document_type: str | None
    document_type_label: str | None
    workbook_department: str | None
    detected_prefix: str | None
    department: CatalogDepartment | None
    department_mapping: str
    classification: CatalogClassification | None
    mapping_status: str
    owner: str | None
    effective_date: dt.date | None
    review_frequency_days: int | None
    review_frequency_unit: str | None
    due_next: dt.date | None
    status: str | None
    notes: str | None
    warnings: list[ImportWarningOut]
    resolution_reason: str | None = None
    resolved_fields: list[str] | None = None
    nonstandard_acknowledged: bool = False
    metadata_issues: list[str] | None = None


def parse_options(raw: str | None) -> ImportPreviewOptions:
    if raw is None or not raw.strip():
        return ImportPreviewOptions()
    try:
        return ImportPreviewOptions.model_validate_json(raw)
    except (ValidationError, ValueError) as error:
        raise ImportPreviewError(
            "options_invalid",
            "Import options could not be read. Check the column mapping and corrections.",
        ) from error


def load_catalog(
    db: Session,
) -> tuple[list[CatalogDepartment], list[CatalogClassification], list[RegisterMatch]]:
    """Read departments, classifications, and register keys. Does not write."""
    departments = [
        CatalogDepartment(row.id, row.code, row.name, row.active)
        for row in db.scalars(select(Department).order_by(Department.display_order, Department.id))
    ]
    classifications = [
        CatalogClassification(row.id, row.code, row.name, row.active)
        for row in db.scalars(
            select(DocumentClassification).order_by(
                DocumentClassification.display_order, DocumentClassification.id
            )
        )
    ]
    matches = [
        RegisterMatch(
            row.id,
            row.department_id,
            row.document_type,
            row.document_number_key,
            normalize_title_key(row.title),
            row.notes,
        )
        for row in db.scalars(select(ControlledDocument))
    ]
    return departments, classifications, matches


def preview_workbook(
    content: bytes,
    *,
    departments: list[CatalogDepartment],
    classifications: list[CatalogClassification],
    register: list[RegisterMatch],
    options: ImportPreviewOptions | None = None,
) -> ImportPreviewOut:
    sheet, headers, matrix = _open_sheet(content)
    resolved = options or ImportPreviewOptions()
    mapping = _resolve_mapping(headers, resolved.column_mapping)
    columns = _column_index(headers, mapping)
    notices = _formula_notices(headers, [row for _, row in matrix], columns)
    parsed = _parse_rows(
        matrix,
        columns,
        departments=departments,
        classifications=classifications,
        options=resolved,
    )
    rows = _dispositions(parsed, register)
    return ImportPreviewOut(
        sheet_name=_printable(sheet.title, 80) or "Sheet",
        headers=[_printable(header, 120) for header in headers],
        column_mapping=mapping,
        notices=notices,
        summary=_summary(rows),
        departments=[
            ImportCatalogChoice(id=row.id, code=row.code, name=row.name, active=row.active)
            for row in departments
        ],
        classifications=[
            ImportCatalogChoice(id=row.id, code=row.code, name=row.name, active=row.active)
            for row in classifications
        ],
        rows=rows,
        persisted=False,
    )


def render_exception_report(preview: ImportPreviewOut) -> bytes:
    """Build an .xlsx of rows that need attention. Cell text is never a formula."""
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Exceptions"
    worksheet.append(
        [
            "Excel Row",
            "Disposition",
            "Document Number",
            "Nonstandard Number",
            "Detected Prefix",
            "Title",
            "Workbook Department",
            "Proposed Department",
            "Proposed Classification",
            "Mapping Status",
            "Document Type",
            "Revision",
            "Owner",
            "Effective Date",
            "Frequency",
            "Next Review Date",
            "Exception Types",
            "Resolution Status",
            "Import Ready",
            "Warnings",
        ]
    )
    attention = [row for row in preview.rows if _needs_attention(row)]
    if not attention:
        worksheet.append(["", "No records require attention."])
    for row in attention:
        worksheet.append(
            [
                row.excel_row,
                _disposition_label(row.disposition),
                _excel_text(row.document_number),
                "Yes" if row.nonstandard_document_number else "No",
                _excel_text(row.detected_prefix),
                _excel_text(row.title),
                _excel_text(row.workbook_department),
                _excel_text(row.department_code),
                _excel_text(row.classification_code),
                row.mapping_status,
                _excel_text(row.document_type_label or row.document_type),
                _excel_text(row.revision),
                _excel_text(row.owner),
                row.effective_date.isoformat() if row.effective_date else None,
                _excel_text(row.frequency_label),
                row.due_next.isoformat() if row.due_next else None,
                _excel_text("; ".join(row.exception_types)),
                row.resolution_status,
                "Yes" if row.import_ready else "No",
                _excel_text("; ".join(item.message for item in row.warnings)),
            ]
        )
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def render_review_export(preview: ImportPreviewOut) -> bytes:
    """Export reviewed mappings and exception decisions. Session-only; no DB writes."""
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Review Decisions"
    worksheet.append(
        [
            "Excel Row",
            "Document Number",
            "Document Title",
            "Original Workbook Department",
            "Proposed Department",
            "Proposed Classification",
            "Document Type",
            "Review Frequency",
            "Next Review Date",
            "Document Status",
            "Exception Types",
            "Resolution Status",
            "Resolved Fields",
            "Resolution Reason",
            "Import Ready",
            "Disposition",
            "Warnings",
        ]
    )
    rows = preview.rows or []
    if not rows:
        worksheet.append(["", "No preview rows."])
    for row in rows:
        worksheet.append(
            [
                row.excel_row,
                _excel_text(row.document_number),
                _excel_text(row.title),
                _excel_text(row.workbook_department),
                _excel_text(
                    f"{row.department_name} ({row.department_code})"
                    if row.department_code
                    else None
                ),
                _excel_text(
                    f"{row.classification_name} ({row.classification_code})"
                    if row.classification_code
                    else None
                ),
                _excel_text(row.document_type_label or row.document_type),
                _excel_text(row.frequency_label),
                row.due_next.isoformat() if row.due_next else None,
                _excel_text(row.status),
                _excel_text("; ".join(row.exception_types)),
                row.resolution_status,
                _excel_text("; ".join(row.resolved_fields)),
                _excel_text(row.resolution_reason),
                "Yes" if row.import_ready else "No",
                _disposition_label(row.disposition),
                _excel_text("; ".join(item.message for item in row.warnings)),
            ]
        )
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _open_sheet(
    content: bytes,
) -> tuple[Worksheet, list[str], list[tuple[int, list[object]]]]:
    if len(content) > MAX_IMPORT_BYTES:
        raise ImportPreviewError(
            "file_too_large",
            "Workbooks are limited to 5 MB.",
            413,
        )
    if not content.startswith(_XLSX_MAGIC):
        raise ImportPreviewError(
            "malformed_workbook",
            "The file could not be read as an Excel workbook.",
        )
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = [name.lower() for name in archive.namelist()]
    except zipfile.BadZipFile as error:
        raise ImportPreviewError(
            "malformed_workbook",
            "The file could not be read as an Excel workbook.",
        ) from error
    if any("vba" in name for name in names):
        raise ImportPreviewError(
            "macro_workbook",
            "Macro-enabled workbooks are not accepted. Save the file as .xlsx and upload it again.",
        )
    try:
        workbook = load_workbook(
            io.BytesIO(content), data_only=False, keep_vba=False, read_only=False
        )
    except Exception as error:
        raise ImportPreviewError(
            "malformed_workbook",
            "The file could not be read as an Excel workbook.",
        ) from error
    sheet = _choose_sheet(workbook.worksheets)
    merges = _merge_lookup(sheet)
    width = min(sheet.max_column or 0, 50)
    if width <= 0 or (sheet.max_row or 0) <= 0:
        raise ImportPreviewError("empty_workbook", "The workbook has no document rows.")
    matrix: list[list[object]] = []
    last_row = min(sheet.max_row or 0, MAX_HEADER_SCAN_ROWS + MAX_PREVIEW_ROWS + 5)
    for row_number in range(1, last_row + 1):
        matrix.append([_cell(sheet, merges, row_number, column) for column in range(1, width + 1)])
    header_index = _header_index(matrix)
    headers = [_header_text(value) for value in matrix[header_index]]
    data = [(index + 1, row) for index, row in enumerate(matrix) if index > header_index]
    if len(data) > MAX_PREVIEW_ROWS:
        raise ImportPreviewError(
            "workbook_too_large",
            "The workbook has too many rows to preview.",
        )
    if not any(not _row_blank(row) for _, row in data):
        raise ImportPreviewError("empty_workbook", "The workbook has no document rows.")
    return sheet, headers, data


def _choose_sheet(sheets: list[Worksheet]) -> Worksheet:
    if not sheets:
        raise ImportPreviewError("empty_workbook", "The workbook has no document rows.")
    return sheets[0]


def _merge_lookup(sheet: Worksheet) -> dict[tuple[int, int], object]:
    lookup: dict[tuple[int, int], object] = {}
    for merged in sheet.merged_cells.ranges:
        top = sheet.cell(merged.min_row, merged.min_col).value
        for row in range(merged.min_row, merged.max_row + 1):
            for column in range(merged.min_col, merged.max_col + 1):
                lookup[(row, column)] = top
    return lookup


def _cell(sheet: Worksheet, merges: dict[tuple[int, int], object], row: int, column: int) -> object:
    if (row, column) in merges:
        return merges[(row, column)]
    return sheet.cell(row, column).value


def _header_index(matrix: list[list[object]]) -> int:
    best_index = -1
    best_score = 0
    for index, row in enumerate(matrix[:MAX_HEADER_SCAN_ROWS]):
        labels = {_normalize_header(value) for value in row if _header_text(value)}
        score = 0
        for aliases in HEADER_ALIASES.values():
            if any(alias in labels for alias in aliases):
                score += 1
        if score > best_score:
            best_score = score
            best_index = index
    if best_index < 0 or best_score < 3:
        raise ImportPreviewError(
            "unrecognized_workbook",
            "The workbook does not contain a recognizable document-list header.",
        )
    return best_index


def _resolve_mapping(
    headers: list[str], requested: ImportColumnMapping | None
) -> ImportColumnMapping:
    if requested is None:
        return _auto_mapping(headers)
    known = {header for header in headers if header}
    payload: dict[str, str | None] = {}
    used: set[str] = set()
    for field in CANONICAL_FIELDS:
        header = getattr(requested, field)
        if header is None or not str(header).strip():
            payload[field] = None
            continue
        match = next((item for item in headers if item == header.strip()), None)
        if match is None or match not in known:
            raise ImportPreviewError(
                "column_mapping_invalid",
                "A mapped column is not in this workbook.",
            )
        if match in used:
            raise ImportPreviewError(
                "column_mapping_invalid",
                "Each spreadsheet column can only be mapped once.",
            )
        used.add(match)
        payload[field] = match
    return ImportColumnMapping.model_validate(payload)


def _auto_mapping(headers: list[str]) -> ImportColumnMapping:
    normalized = [(header, _normalize_header(header)) for header in headers if header]
    used: set[str] = set()
    payload: dict[str, str | None] = {}
    for field in CANONICAL_FIELDS:
        chosen: str | None = None
        for alias in HEADER_ALIASES[field]:
            for header, label in normalized:
                if header in used:
                    continue
                if label == alias:
                    chosen = header
                    break
            if chosen:
                break
        if chosen:
            used.add(chosen)
        payload[field] = chosen
    return ImportColumnMapping.model_validate(payload)


def _column_index(headers: list[str], mapping: ImportColumnMapping) -> dict[str, int | None]:
    positions = {header: index for index, header in enumerate(headers)}
    return {
        field: positions.get(getattr(mapping, field)) if getattr(mapping, field) else None
        for field in CANONICAL_FIELDS
    }


def _formula_notices(
    headers: list[str],
    matrix: list[list[object]],
    columns: dict[str, int | None],
) -> list[ImportWarningOut]:
    mapped = {index for index in columns.values() if index is not None}
    notices: list[ImportWarningOut] = []
    for index, header in enumerate(headers):
        if not header or index in mapped:
            continue
        values = [row[index] for row in matrix if index < len(row) and row[index] not in (None, "")]
        if values and all(_is_formula(value) for value in values):
            notices.append(
                ImportWarningOut(
                    code="formula_column_ignored",
                    message=(f"{header} contains spreadsheet formulas and was not evaluated."),
                )
            )
    return notices


def _parse_rows(
    matrix: list[tuple[int, list[object]]],
    columns: dict[str, int | None],
    *,
    departments: list[CatalogDepartment],
    classifications: list[CatalogClassification],
    options: ImportPreviewOptions,
) -> list[_Parsed]:
    parsed: list[_Parsed] = []
    carried_department: str | None = None
    for excel_row, source in matrix:
        if _row_blank(source):
            carried_department = None
            continue
        workbook_department, carried_department = _department_text(
            _mapped(source, columns, "department"), carried_department
        )
        warnings: list[ImportWarningOut] = []
        number, number_key, nonstandard = _document_number(
            _mapped(source, columns, "document_number"), warnings
        )
        title = _limited_text(
            _mapped(source, columns, "title"), "title", "Document name", 500, warnings
        )
        revision = _limited_text(
            _mapped(source, columns, "revision"), "revision", "Revision", 50, warnings
        )
        document_type, type_label = _document_type(
            _mapped(source, columns, "document_type"), warnings
        )
        # Nonstandard numbers such as N/A have no approved prefix; do not invent one.
        prefix = None if nonstandard else _document_prefix(number)
        resolution = options.row_resolutions.get(str(excel_row))
        classification_override = options.classification_overrides.get(str(excel_row))
        if resolution is not None and resolution.classification_id is not None:
            classification_override = resolution.classification_id
        department, classification, mapping_status = _resolve_prefix_mapping(
            workbook_department=workbook_department,
            document_number=number,
            detected_prefix=prefix,
            departments=departments,
            classifications=classifications,
            department_overrides=options.department_overrides,
            classification_override=classification_override,
            classification_value=_mapped(source, columns, "classification"),
            classification_column_mapped=columns["classification"] is not None,
            warnings=warnings,
        )
        owner = _limited_text(_mapped(source, columns, "owner"), "owner", "Owner", 200, warnings)
        effective, effective_invalid = _parse_date(_mapped(source, columns, "effective_date"))
        if effective_invalid == "formula":
            warnings.append(
                _warning("formula_ignored", "Effective date is a formula and was not evaluated.")
            )
        elif effective_invalid == "invalid":
            warnings.append(_warning("invalid_effective_date", "Effective date could not be read."))
        due_next, due_invalid = _parse_date(_mapped(source, columns, "next_review_date"))
        if due_invalid == "formula":
            warnings.append(
                _warning("formula_ignored", "Next review date is a formula and was not evaluated.")
            )
        elif due_invalid == "invalid":
            warnings.append(
                _warning("invalid_next_review_date", "Next review date could not be read.")
            )
        interval, unit = _frequency(
            _mapped(source, columns, "frequency"), effective, due_next, warnings
        )
        status = _status(_mapped(source, columns, "document_status"), warnings)
        notes = _notes(_mapped(source, columns, "notes"), warnings)
        _require_text(number, "missing_document_number", "Document number is missing.", warnings)
        _require_text(title, "missing_title", "Document name is missing.", warnings)
        _require_text(revision, "missing_revision", "Revision is missing.", warnings)
        _require_text(owner, "missing_owner", "Owner is missing.", warnings)
        if workbook_department is None and department is None:
            warnings.append(_warning("missing_department", "Department is missing."))
        type_value = _mapped(source, columns, "document_type")
        unsupported = any(item.code == "unsupported_document_type" for item in warnings)
        if document_type is None and not unsupported and not _text(type_value):
            warnings.append(_warning("missing_document_type", "Document type is missing."))
        if nonstandard and classification is None:
            warnings.append(
                _warning(
                    "mapping_approval_required",
                    "Nonstandard document number requires an explicit classification "
                    "selection (GEN is available) before import.",
                )
            )
        (
            department,
            classification,
            mapping_status,
            interval,
            unit,
            due_next,
            status,
            warnings,
            resolved_fields,
            resolution_reason,
            nonstandard_acknowledged,
            metadata_issues,
        ) = _apply_row_resolution(
            departments=departments,
            classifications=classifications,
            department=department,
            classification=classification,
            mapping_status=mapping_status,
            review_frequency_days=interval,
            review_frequency_unit=unit,
            due_next=due_next,
            effective_date=effective,
            status=status,
            nonstandard=nonstandard,
            warnings=warnings,
            resolution=resolution,
        )
        parsed.append(
            _Parsed(
                excel_row=excel_row,
                document_number=number,
                number_key=number_key,
                nonstandard_number=nonstandard,
                title=title,
                revision=revision,
                document_type=document_type,
                document_type_label=type_label,
                workbook_department=workbook_department,
                detected_prefix=prefix,
                department=department,
                department_mapping=mapping_status,
                classification=classification,
                mapping_status=mapping_status,
                owner=owner,
                effective_date=effective,
                review_frequency_days=interval,
                review_frequency_unit=unit,
                due_next=due_next,
                status=status,
                notes=notes,
                warnings=warnings,
                resolution_reason=resolution_reason,
                resolved_fields=resolved_fields,
                nonstandard_acknowledged=nonstandard_acknowledged,
                metadata_issues=metadata_issues,
            )
        )
    if len(parsed) > MAX_PREVIEW_ROWS:
        raise ImportPreviewError(
            "workbook_too_large",
            "The workbook has too many rows to preview.",
        )
    return parsed


def _dispositions(
    parsed: list[_Parsed], register: list[RegisterMatch]
) -> list[ImportPreviewRowOut]:
    workbook_keys: Counter[tuple[object, ...]] = Counter()
    for row in parsed:
        key = _workbook_key(row)
        if key is not None:
            workbook_keys[key] += 1
    register_index: dict[tuple[int, str, str], list[RegisterMatch]] = {}
    register_by_id = {match.document_id: match for match in register}
    for match in register:
        register_index.setdefault(
            (match.department_id, match.document_type, match.document_number_key), []
        ).append(match)
    output: list[ImportPreviewRowOut] = []
    for row in parsed:
        warnings = list(row.warnings)
        duplicate = False
        workbook_key = _workbook_key(row)
        if workbook_key is not None and workbook_keys[workbook_key] > 1:
            duplicate = True
            warnings.append(
                _warning(
                    "duplicate_in_workbook",
                    "This document number is repeated for the same department and type."
                    if not row.nonstandard_number
                    else "This nonstandard number and title are repeated for the same "
                    "department and type.",
                )
            )
        matched_ids: list[int] = []
        if row.department is not None and row.document_type and row.number_key:
            candidates = register_index.get(
                (row.department.id, row.document_type, row.number_key), []
            )
            if row.nonstandard_number:
                title_key = normalize_title_key(row.title or "")
                matched_ids = [
                    match.document_id for match in candidates if match.title_key == title_key
                ]
            else:
                matched_ids = [match.document_id for match in candidates]
        if len(matched_ids) > 1:
            warnings.append(
                _warning(
                    "multiple_register_matches",
                    "More than one register document matches this department, type, and number.",
                )
            )
        matches_register = bool(matched_ids)
        matched_id = matched_ids[0] if matched_ids else None
        matched_notes = (
            register_by_id[matched_id].notes if matched_id in register_by_id else None
        )
        codes = {item.code for item in warnings}
        department = row.department
        classification = row.classification
        # Nonstandard numbers need review/approval but are not automatic rejects.
        if codes & _BLOCKING:
            disposition = "manual_review"
        elif duplicate:
            disposition = "duplicate_in_workbook"
        elif matches_register:
            disposition = "potential_update"
        elif row.nonstandard_number and classification is None:
            disposition = "manual_review"
        else:
            disposition = "new_document"
        frequency_label = None
        if row.review_frequency_days and row.review_frequency_unit:
            frequency_label = format_frequency_label(
                row.review_frequency_days, row.review_frequency_unit
            )
        exception_types = _exception_types(warnings, nonstandard=row.nonstandard_number)
        import_ready = _import_ready(
            disposition=disposition,
            warnings=warnings,
            nonstandard=row.nonstandard_number,
            classification=classification,
            acknowledged=row.nonstandard_acknowledged,
        )
        resolved_fields = list(row.resolved_fields or [])
        resolution_status = _resolution_status(
            exception_types=exception_types,
            import_ready=import_ready,
            resolved_fields=resolved_fields,
            warnings=warnings,
        )
        notes_changed = (
            disposition == "potential_update"
            and row.notes is not None
            and row.notes != matched_notes
        )
        metadata_issues = list(row.metadata_issues or [])
        output.append(
            ImportPreviewRowOut(
                excel_row=row.excel_row,
                disposition=disposition,  # type: ignore[arg-type]
                document_number=row.document_number,
                title=row.title,
                revision=row.revision,
                document_type=row.document_type,
                document_type_label=row.document_type_label,
                workbook_department=row.workbook_department,
                detected_prefix=row.detected_prefix,
                nonstandard_document_number=row.nonstandard_number,
                department_id=department.id if department else None,
                department_code=department.code if department else None,
                department_name=department.name if department else None,
                department_mapping=row.department_mapping,  # type: ignore[arg-type]
                classification_id=classification.id if classification else None,
                classification_code=classification.code if classification else None,
                classification_name=classification.name if classification else None,
                mapping_status=row.mapping_status,  # type: ignore[arg-type]
                owner=row.owner,
                effective_date=row.effective_date,
                review_frequency_days=row.review_frequency_days,
                review_frequency_unit=row.review_frequency_unit,
                frequency_label=frequency_label,
                due_next=row.due_next,
                status=row.status,
                notes=row.notes,
                matched_document_id=matched_id,
                matched_document_notes=matched_notes,
                notes_changed=notes_changed,
                matches_register=matches_register,
                duplicate_in_workbook=duplicate,
                warnings=warnings,
                exception_types=exception_types,
                metadata_issues=metadata_issues,
                needs_metadata_verification=bool(metadata_issues),
                resolution_status=resolution_status,  # type: ignore[arg-type]
                import_ready=import_ready,
                resolution_reason=row.resolution_reason,
                resolved_fields=resolved_fields,
            )
        )
    return output


def _summary(rows: list[ImportPreviewRowOut]) -> ImportPreviewSummaryOut:
    valid = sum(1 for row in rows if row.disposition == "new_document" and not row.warnings)
    return ImportPreviewSummaryOut(
        total_rows=len(rows),
        valid_records=valid,
        attention_records=len(rows) - valid,
        potential_duplicates=sum(
            1 for row in rows if row.duplicate_in_workbook or row.matches_register
        ),
        missing_required=sum(
            1 for row in rows if any(item.code in _MISSING_REQUIRED for item in row.warnings)
        ),
        department_exceptions=sum(
            1 for row in rows if any(item.code in _DEPARTMENT_EXCEPTION for item in row.warnings)
        ),
        frequency_exceptions=sum(
            1 for row in rows if any(item.code in _FREQUENCY_EXCEPTION for item in row.warnings)
        ),
        mapping_conflicts=sum(
            1 for row in rows if any(item.code == "mapping_conflict" for item in row.warnings)
        ),
        unknown_prefixes=sum(
            1
            for row in rows
            if any(
                item.code in {"unknown_prefix", "unexpected_maintenance_prefix"}
                for item in row.warnings
            )
        ),
        nonstandard_numbers=sum(1 for row in rows if row.nonstandard_document_number),
        unresolved_exceptions=sum(1 for row in rows if row.resolution_status == "unresolved"),
        resolved_exceptions=sum(1 for row in rows if row.resolution_status == "resolved"),
        import_ready_records=sum(1 for row in rows if row.import_ready),
    )


def _apply_row_resolution(
    *,
    departments: list[CatalogDepartment],
    classifications: list[CatalogClassification],
    department: CatalogDepartment | None,
    classification: CatalogClassification | None,
    mapping_status: str,
    review_frequency_days: int | None,
    review_frequency_unit: str | None,
    due_next: dt.date | None,
    effective_date: dt.date | None,
    status: str | None,
    nonstandard: bool,
    warnings: list[ImportWarningOut],
    resolution: ImportRowResolution | None,
) -> tuple[
    CatalogDepartment | None,
    CatalogClassification | None,
    str,
    int | None,
    str | None,
    dt.date | None,
    str | None,
    list[ImportWarningOut],
    list[str],
    str | None,
    bool,
    list[str],
]:
    """Apply session-only per-row corrections and revalidate affected warnings."""
    if resolution is None:
        return (
            department,
            classification,
            mapping_status,
            review_frequency_days,
            review_frequency_unit,
            due_next,
            status,
            warnings,
            [],
            None,
            False,
            [],
        )

    resolved_fields: list[str] = []
    metadata_issues: list[str] = []
    kept = list(warnings)

    if resolution.department_code:
        department = _require_department(departments, resolution.department_code, kept)
        mapping_status = "override"
        kept = _drop_warnings(
            kept,
            {
                "unmapped_department",
                "department_ambiguous",
                "mapping_conflict",
                "missing_department",
                "unknown_prefix",
                "unexpected_maintenance_prefix",
            },
        )
        resolved_fields.append("department")

    if resolution.accept_proposed_mapping and department is not None:
        if mapping_status == "conflict":
            mapping_status = "mapped"
        kept = _drop_warnings(kept, {"mapping_conflict"})
        if "mapping_conflict" not in resolved_fields:
            resolved_fields.append("mapping_conflict")

    if resolution.classification_id is not None:
        match = next(
            (row for row in classifications if row.id == resolution.classification_id),
            None,
        )
        if match is None:
            raise ImportPreviewError(
                "classification_override_invalid",
                "Choose a configured classification for each correction.",
            )
        classification = match
        if not match.active:
            kept.append(
                _warning("classification_inactive", "The selected classification is inactive.")
            )
        kept = _drop_warnings(
            kept,
            {
                "classification_unmapped",
                "classification_ambiguous",
                "mapping_approval_required",
            },
        )
        resolved_fields.append("classification")

    acknowledged = bool(resolution.acknowledge_nonstandard)
    if acknowledged and nonstandard and classification is not None:
        kept = _drop_warnings(kept, {"mapping_approval_required"})
        resolved_fields.append("nonstandard")

    frequency_changed = False
    if resolution.review_frequency_days is not None and resolution.review_frequency_unit:
        review_frequency_days = resolution.review_frequency_days
        review_frequency_unit = resolution.review_frequency_unit
        kept = _drop_warnings(
            kept,
            {
                "frequency_confirmation_required",
                "unrecognized_frequency",
                "missing_frequency",
                "schedule_inconsistent",
            },
        )
        frequency_changed = True
        resolved_fields.append("frequency")
    elif resolution.confirm_frequency and review_frequency_days and review_frequency_unit:
        kept = _drop_warnings(kept, {"frequency_confirmation_required"})
        resolved_fields.append("frequency")

    if resolution.due_next is not None:
        due_next = resolution.due_next
        kept = _drop_warnings(kept, {"invalid_next_review_date", "schedule_inconsistent"})
        frequency_changed = True
        resolved_fields.append("due_next")

    if (
        frequency_changed
        and effective_date is not None
        and due_next is not None
        and review_frequency_days
        and review_frequency_unit
    ):
        expected = advance_by_frequency(
            effective_date, review_frequency_days, review_frequency_unit
        )
        if expected != due_next and not resolution.confirm_schedule:
            kept.append(
                _warning(
                    "schedule_inconsistent",
                    "Next review date does not match the effective date plus the "
                    "review frequency. The workbook date is preserved.",
                )
            )

    if resolution.confirm_schedule:
        kept = _drop_warnings(kept, {"schedule_inconsistent"})
        resolved_fields.append("schedule")

    if resolution.status:
        code = _STATUS_ALIASES.get(resolution.status.casefold(), resolution.status.casefold())
        if code not in DOCUMENT_STATUSES:
            raise ImportPreviewError(
                "status_override_invalid",
                "Choose a configured document status for each correction.",
            )
        status = code
        kept = _drop_warnings(kept, {"missing_status", "unsupported_status"})
        resolved_fields.append("status")

    if resolution.accept_metadata_exceptions:
        present = {item.code for item in kept} & METADATA_EXCEPTION_CODES
        if present:
            metadata_issues = sorted(present)
            if present & {"missing_status", "unsupported_status"}:
                # Preserve original due dates and leave frequency unset; default
                # only the document status so the row can import as Active.
                status = status if status in DOCUMENT_STATUSES else "active"
            kept = _drop_warnings(kept, set(METADATA_EXCEPTION_CODES))
            resolved_fields.append("metadata_exceptions")

    # Preserve informational nonstandard warnings even after acknowledgment.
    reason = resolution.reason.strip() if resolution.reason else None
    return (
        department,
        classification,
        mapping_status,
        review_frequency_days,
        review_frequency_unit,
        due_next,
        status,
        kept,
        resolved_fields,
        reason,
        acknowledged,
        metadata_issues,
    )


def _drop_warnings(warnings: list[ImportWarningOut], codes: set[str]) -> list[ImportWarningOut]:
    return [item for item in warnings if item.code not in codes]


def _exception_types(warnings: list[ImportWarningOut], *, nonstandard: bool) -> list[str]:
    labels: list[str] = []
    seen: set[str] = set()
    for item in warnings:
        label = _EXCEPTION_LABELS.get(item.code)
        if label and label not in seen:
            seen.add(label)
            labels.append(label)
    if nonstandard and "Nonstandard number" not in seen:
        labels.append("Nonstandard number")
    for item in warnings:
        if item.code in _MISSING_REQUIRED and "Missing required" not in seen:
            seen.add("Missing required")
            labels.append("Missing required")
            break
    return labels


def _import_ready(
    *,
    disposition: str,
    warnings: list[ImportWarningOut],
    nonstandard: bool,
    classification: CatalogClassification | None,
    acknowledged: bool,
) -> bool:
    if disposition not in {"new_document", "potential_update"}:
        return False
    codes = {item.code for item in warnings}
    if codes & _IMPORT_GATE:
        return False
    return not (nonstandard and (classification is None or not acknowledged))


def _resolution_status(
    *,
    exception_types: list[str],
    import_ready: bool,
    resolved_fields: list[str],
    warnings: list[ImportWarningOut],
) -> str:
    gated = {item.code for item in warnings} & _IMPORT_GATE
    if gated or not import_ready:
        if exception_types or gated:
            return "unresolved"
        return "clear"
    if resolved_fields:
        return "resolved"
    if exception_types:
        # Informational leftovers (e.g. nonstandard) without an explicit resolution.
        return "unresolved"
    return "clear"


def _workbook_key(row: _Parsed) -> tuple[object, ...] | None:
    if not row.number_key or not row.document_type:
        return None
    if row.department is not None:
        dept_key = f"id:{row.department.id}"
    else:
        dept_key = (row.workbook_department or "").casefold()
    if row.nonstandard_number:
        return (
            dept_key,
            row.document_type,
            row.number_key,
            normalize_title_key(row.title or ""),
        )
    return (dept_key, row.document_type, row.number_key)


def _department_text(value: object, carried: str | None) -> tuple[str | None, str | None]:
    text = _text(value)
    if text:
        return text, text
    if carried:
        return carried, carried
    return None, None


def _document_prefix(document_number: str | None) -> str | None:
    if not document_number:
        return None
    match = re.match(r"^([A-Za-z]+)", document_number.strip())
    return match.group(1).upper() if match else None


def _resolve_prefix_mapping(
    *,
    workbook_department: str | None,
    document_number: str | None,
    detected_prefix: str | None,
    departments: list[CatalogDepartment],
    classifications: list[CatalogClassification],
    department_overrides: dict[str, str],
    classification_override: int | None,
    classification_value: object,
    classification_column_mapped: bool,
    warnings: list[ImportWarningOut],
) -> tuple[CatalogDepartment | None, CatalogClassification | None, str]:
    """Propose department/classification from the approved document prefix.

    Column A is preserved for display and conflict checks. Administrator
    overrides win. Conflicts are proposed from the prefix but not auto-approved.
    """
    group_code = _workbook_group_department(workbook_department)
    prefix_class_code: str | None = None
    prefix_dept_code: str | None = None
    mapping_status = "unmapped"

    if detected_prefix == "MAINT":
        warnings.append(
            _warning(
                "unexpected_maintenance_prefix",
                "MAINT is not an approved document prefix. Use MANT for Maintenance documents.",
            )
        )
    elif detected_prefix and detected_prefix in DOCUMENT_PREFIX_MAP:
        prefix_class_code, prefix_dept_code = DOCUMENT_PREFIX_MAP[detected_prefix]
    elif detected_prefix:
        warnings.append(
            _warning(
                "unknown_prefix",
                f"Document prefix '{detected_prefix}' is not an approved mapping.",
            )
        )

    department: CatalogDepartment | None = None
    if workbook_department:
        override_code = _override_code(workbook_department, department_overrides)
        if override_code is not None:
            department = _require_department(departments, override_code, warnings)
            mapping_status = "override"
        elif prefix_dept_code:
            department = _department_by_code(departments, prefix_dept_code)
            if department is None:
                warnings.append(
                    _warning(
                        "unmapped_department",
                        "The proposed owning department is not in the catalog.",
                    )
                )
                mapping_status = "unmapped"
            else:
                if not department.active:
                    warnings.append(
                        _warning("department_inactive", "The proposed department is inactive.")
                    )
                if group_code and group_code != prefix_dept_code:
                    warnings.append(
                        _warning(
                            "mapping_conflict",
                            "Workbook department and document prefix disagree. "
                            f"Column A is '{workbook_department}'; prefix '{detected_prefix}' "
                            f"proposes {prefix_dept_code}. Confirm the mapping.",
                        )
                    )
                    mapping_status = "conflict"
                else:
                    mapping_status = "mapped"
        else:
            exact = _exact_department(workbook_department, departments)
            if exact == "ambiguous":
                warnings.append(
                    _warning(
                        "department_ambiguous",
                        "More than one department matches this label. Select the department.",
                    )
                )
            elif isinstance(exact, CatalogDepartment):
                department = exact
                mapping_status = "mapped"
                if not exact.active:
                    warnings.append(
                        _warning("department_inactive", "The proposed department is inactive.")
                    )
            elif group_code:
                department = _department_by_code(departments, group_code)
                if department is not None:
                    mapping_status = "mapped"
                    if not department.active:
                        warnings.append(
                            _warning(
                                "department_inactive",
                                "The proposed department is inactive.",
                            )
                        )
                else:
                    warnings.append(
                        _warning(
                            "unmapped_department",
                            "This department label is not an unambiguous match. "
                            "Select a department.",
                        )
                    )
            else:
                warnings.append(
                    _warning(
                        "unmapped_department",
                        "This department label is not an unambiguous match. Select a department.",
                    )
                )
    elif prefix_dept_code:
        department = _department_by_code(departments, prefix_dept_code)
        mapping_status = "mapped" if department is not None else "unmapped"
        if department is None:
            warnings.append(
                _warning(
                    "unmapped_department",
                    "The proposed owning department is not in the catalog.",
                )
            )
        elif not department.active:
            warnings.append(_warning("department_inactive", "The proposed department is inactive."))
    elif document_number is None:
        pass
    else:
        warnings.append(
            _warning(
                "unmapped_department",
                "No approved prefix or department mapping was found. Select a department.",
            )
        )

    classification = _resolve_classification(
        classifications=classifications,
        override_id=classification_override,
        prefix_code=prefix_class_code,
        column_value=classification_value,
        column_mapped=classification_column_mapped,
        warnings=warnings,
    )
    if mapping_status == "override" and classification_override is not None:
        pass
    elif mapping_status == "mapped" and classification is None and prefix_class_code:
        warnings.append(
            _warning(
                "classification_unmapped",
                "The proposed classification is not in the catalog.",
            )
        )
    return department, classification, mapping_status


def _workbook_group_department(label: str | None) -> str | None:
    if not label:
        return None
    return WORKBOOK_GROUP_DEPARTMENTS.get(label.casefold())


def _override_code(label: str, overrides: dict[str, str]) -> str | None:
    folded = label.casefold()
    for key, code in overrides.items():
        if key.strip().casefold() == folded and code.strip():
            return code.strip().upper()
    return None


def _exact_department(
    label: str, departments: list[CatalogDepartment]
) -> CatalogDepartment | str | None:
    folded = label.casefold()
    by_code = [row for row in departments if row.code.casefold() == folded]
    if len(by_code) == 1:
        return by_code[0]
    by_name = [row for row in departments if row.name.casefold() == folded]
    if len(by_name) == 1:
        return by_name[0]
    if len(by_name) > 1:
        return "ambiguous"
    return None


def _department_by_code(
    departments: list[CatalogDepartment], code: str
) -> CatalogDepartment | None:
    folded = code.casefold()
    return next((row for row in departments if row.code.casefold() == folded), None)


def _require_department(
    departments: list[CatalogDepartment],
    code: str,
    warnings: list[ImportWarningOut],
) -> CatalogDepartment:
    match = _department_by_code(departments, code)
    if match is None:
        raise ImportPreviewError(
            "department_override_invalid",
            "Choose a configured department for each correction.",
        )
    if not match.active:
        warnings.append(_warning("department_inactive", "The selected department is inactive."))
    return match


def _classification_by_code(
    classifications: list[CatalogClassification], code: str
) -> CatalogClassification | None:
    folded = code.casefold()
    return next((row for row in classifications if row.code.casefold() == folded), None)


def _resolve_classification(
    *,
    classifications: list[CatalogClassification],
    override_id: int | None,
    prefix_code: str | None,
    column_value: object,
    column_mapped: bool,
    warnings: list[ImportWarningOut],
) -> CatalogClassification | None:
    if override_id is not None:
        match = next((row for row in classifications if row.id == override_id), None)
        if match is None:
            raise ImportPreviewError(
                "classification_override_invalid",
                "Choose a configured classification for each correction.",
            )
        if not match.active:
            warnings.append(
                _warning("classification_inactive", "The selected classification is inactive.")
            )
        return match
    if prefix_code:
        match = _classification_by_code(classifications, prefix_code)
        if match is not None:
            if not match.active:
                warnings.append(
                    _warning(
                        "classification_inactive",
                        "The proposed classification is inactive.",
                    )
                )
            return match
    text = _text(column_value)
    if not column_mapped or text is None:
        return None
    if _is_formula(column_value):
        warnings.append(
            _warning("formula_ignored", "Classification is a formula and was not evaluated.")
        )
        return None
    folded = text.casefold()
    by_code = [row for row in classifications if row.code.casefold() == folded]
    if len(by_code) == 1:
        return by_code[0]
    by_name = [row for row in classifications if row.name.casefold() == folded]
    if len(by_name) == 1:
        return by_name[0]
    if len(by_name) > 1:
        warnings.append(
            _warning(
                "classification_ambiguous",
                "More than one classification matches this label. Select the classification.",
            )
        )
        return None
    warnings.append(
        _warning(
            "classification_unmapped",
            "This classification is not in the catalog. Select a classification.",
        )
    )
    return None


def _document_number(
    value: object, warnings: list[ImportWarningOut]
) -> tuple[str | None, str | None, bool]:
    if _is_formula(value):
        warnings.append(
            _warning("formula_ignored", "Document number is a formula and was not evaluated.")
        )
        return None, None, False
    text = _text(value)
    if text is None:
        return None, None, False
    folded = text.casefold()
    if folded in _MISSING_NUMBER_PLACEHOLDERS:
        return None, None, False
    try:
        number = normalize_document_number(text)
    except DocumentRuleError:
        warnings.append(_warning("value_too_long", "Document number is too long."))
        return None, None, False
    number_key = normalize_document_number_key(number)
    if number_key in NONSTANDARD_DOCUMENT_NUMBERS or is_nonstandard_document_number(number):
        # Preserve the entered form (e.g. N/A). Informational — not a missing number.
        warnings.append(
            _warning(
                "nonstandard_document_number",
                "Document number is an approved nonstandard value. Preserve it and "
                "confirm classification before import. Permanent identity remains the "
                "register document ID.",
            )
        )
        return number, number_key, True
    return number, number_key, False


def _document_type(
    value: object, warnings: list[ImportWarningOut]
) -> tuple[str | None, str | None]:
    if _is_formula(value):
        warnings.append(
            _warning("formula_ignored", "Document type is a formula and was not evaluated.")
        )
        return None, None
    text = _text(value)
    if text is None:
        return None, None
    folded = text.casefold()
    for code, label in DOCUMENT_TYPES.items():
        if folded in {code.casefold(), label.casefold()}:
            return code, label
    warnings.append(
        _warning(
            "unsupported_document_type",
            f"Document type '{text}' is not a configured type.",
        )
    )
    return None, text


def _frequency(
    value: object,
    effective: dt.date | None,
    due_next: dt.date | None,
    warnings: list[ImportWarningOut],
) -> tuple[int | None, str | None]:
    if _is_formula(value):
        warnings.append(
            _warning("formula_ignored", "Frequency is a formula and was not evaluated.")
        )
        return None, None
    text = _text(value)
    if text is None:
        warnings.append(_warning("missing_frequency", "Review frequency is missing."))
        return None, None
    key = re.sub(r"\s+", " ", text.casefold())
    interval: int | None = None
    unit: str | None = None
    if key in _ANNUAL:
        interval, unit = 1, "years"
    elif key in _FREQUENCY_CONFIRMATION:
        warnings.append(
            _warning(
                "frequency_confirmation_required",
                "Biannual can mean twice a year or every two years. Confirm the frequency.",
            )
        )
        return None, None
    else:
        match = re.fullmatch(r"(?:every\s+)?(\d+)\s+(years?|months?|days?)", key)
        if match:
            interval = int(match.group(1))
            word = match.group(2)
            if word.startswith("year"):
                unit = "years"
            elif word.startswith("month"):
                unit = "months"
            else:
                unit = "days"
            if interval < 1:
                interval, unit = None, None
        if interval is None or unit is None:
            warnings.append(
                _warning(
                    "unrecognized_frequency",
                    "Review frequency was not recognized. Confirm the interval.",
                )
            )
            return None, None
    if effective is not None and due_next is not None:
        expected = advance_by_frequency(effective, interval, unit)
        if expected != due_next:
            warnings.append(
                _warning(
                    "schedule_inconsistent",
                    "Next review date does not match the effective date plus the review frequency. "
                    "The workbook date is preserved.",
                )
            )
    return interval, unit


def _status(value: object, warnings: list[ImportWarningOut]) -> str | None:
    if _is_formula(value):
        warnings.append(
            _warning("formula_ignored", "Document status is a formula and was not evaluated.")
        )
        return None
    text = _text(value)
    if text is None:
        warnings.append(_warning("missing_status", "Document status is missing."))
        return None
    code = _STATUS_ALIASES.get(text.casefold())
    if code is None or code not in DOCUMENT_STATUSES:
        warnings.append(_warning("unsupported_status", "Document status was not recognized."))
        return None
    return code


def _parse_date(value: object) -> tuple[dt.date | None, str | None]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, None
    if _is_formula(value):
        return None, "formula"
    if isinstance(value, dt.datetime):
        return value.date(), None
    if isinstance(value, dt.date):
        return value, None
    if isinstance(value, str):
        text = value.strip()
        for fmt in _DATE_FORMATS:
            try:
                return dt.datetime.strptime(text, fmt).date(), None
            except ValueError:
                continue
    return None, "invalid"


def _notes(value: object, warnings: list[ImportWarningOut]) -> str | None:
    """Preserve workbook note text, including line breaks."""
    if _is_formula(value):
        warnings.append(
            _warning("formula_ignored", "Notes contain a formula and were not evaluated.")
        )
        return None
    if value is None:
        return None
    if isinstance(value, (dt.datetime, dt.date)):
        return None
    text = str(value).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    if len(text) > MAX_NOTES_LENGTH:
        warnings.append(_warning("value_too_long", "Notes were shortened for preview."))
        return text[:MAX_NOTES_LENGTH]
    return text


def _limited_text(
    value: object,
    field: str,
    label: str,
    limit: int,
    warnings: list[ImportWarningOut],
) -> str | None:
    if _is_formula(value):
        warnings.append(_warning("formula_ignored", f"{label} is a formula and was not evaluated."))
        return None
    text = _text(value)
    if text is None:
        return None
    if len(text) > limit:
        warnings.append(_warning("value_too_long", f"{label} is too long."))
        return None
    return text if field != "unused" else text


def _require_text(
    value: str | None, code: str, message: str, warnings: list[ImportWarningOut]
) -> None:
    if value is None and not any(item.code == code for item in warnings):
        warnings.append(_warning(code, message))


def _mapped(row: list[object], columns: dict[str, int | None], field: str) -> object:
    index = columns.get(field)
    if index is None or index >= len(row):
        return None
    return row[index]


def _row_blank(row: list[object]) -> bool:
    return all(_text(value) is None and not _is_formula(value) for value in row)


def _text(value: object) -> str | None:
    if value is None or _is_formula(value):
        return None
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    text = str(value).strip()
    text = re.sub(r"\s+", " ", text)
    return text or None


def _header_text(value: object) -> str:
    text = _text(value)
    return text or ""


def _normalize_header(value: object) -> str:
    return _header_text(value).casefold()


def _is_formula(value: object) -> bool:
    return isinstance(value, str) and value.lstrip().startswith("=")


def _warning(code: str, message: str) -> ImportWarningOut:
    return ImportWarningOut(code=code, message=message)


def _printable(value: str, limit: int) -> str:
    cleaned = "".join(char for char in value if char.isprintable())
    return cleaned.strip()[:limit]


def _excel_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = _printable(value, 2_000)
    if text[:1] in {"=", "+", "-", "@"}:
        return f"'{text}"
    return text


def _needs_attention(row: ImportPreviewRowOut) -> bool:
    if row.disposition != "new_document":
        return True
    if row.nonstandard_document_number:
        return True
    return bool(row.warnings)


def _disposition_label(disposition: str) -> str:
    return {
        "new_document": "New document",
        "potential_update": "Potential update",
        "duplicate_in_workbook": "Duplicate within workbook",
        "manual_review": "Requires manual review",
    }.get(disposition, disposition)
