"""Preview-only Document Control workbook import. Nothing is written."""

from __future__ import annotations

import base64
import datetime as dt
import io
import sys
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Connection, Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.import_preview import (
    CatalogClassification,
    CatalogDepartment,
    RegisterMatch,
    preview_workbook,
    render_review_export,
)
from app.documents.models import ControlledDocument
from app.documents.register_service import create_controlled_document
from app.documents.schemas import (
    ControlledDocumentCreate,
    ImportPreviewOptions,
    ImportRowResolution,
)
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
ACTOR_ID = "00000000-0000-4000-8000-000000000071"

DEPARTMENTS = [
    CatalogDepartment(1, "PROD", "Production", True),
    CatalogDepartment(2, "QUAL", "Quality", True),
    CatalogDepartment(3, "MAINT", "Maintenance", True),
    CatalogDepartment(4, "ENV", "Environmental", True),
    CatalogDepartment(5, "LAB", "Laboratory", True),
    CatalogDepartment(6, "SAFE", "Safety", True),
    CatalogDepartment(7, "ENG", "Engineering", True),
    CatalogDepartment(8, "IT", "Information Technology", True),
    CatalogDepartment(9, "CSR", "Customer Service", True),
    CatalogDepartment(10, "LOG", "Logistics", True),
]
CLASSIFICATIONS = [
    CatalogClassification(1, "CTRL", "Controlled", True),
    CatalogClassification(2, "REF", "Reference", True),
    CatalogClassification(3, "EXT", "External", True),
    CatalogClassification(4, "INFO", "Informational", True),
    CatalogClassification(10, "CSR", "Customer Service", True),
    CatalogClassification(11, "EMS", "Environmental Management System", True),
    CatalogClassification(12, "MANT", "Maintenance", True),
    CatalogClassification(13, "LAB", "Quality Control / Laboratory", True),
    CatalogClassification(14, "PSM", "Process Safety Management", True),
    CatalogClassification(15, "QMS", "Quality Management System", True),
    CatalogClassification(16, "RMS", "Raw Material Specification", True),
    CatalogClassification(17, "SMS", "Safety Management System", True),
    CatalogClassification(18, "TS", "Technical Service", True),
    CatalogClassification(19, "WHS", "Warehouse", True),
    CatalogClassification(20, "GEN", "General / Unclassified", True),
]


def _workbook(rows: list[list[object]], *, header_row: int = 1) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    headers = [
        "Department",
        "Document Number",
        "Revision Number",
        "Document Type",
        "Document Name",
        "Owner",
        "Effective Date",
        "Frequency",
        "Next Review Date",
        "Review Status",
        "Document Status",
        "Notes",
    ]
    for column, header in enumerate(headers, start=1):
        sheet.cell(header_row, column, header)
    for offset, values in enumerate(rows):
        for column, value in enumerate(values, start=1):
            sheet.cell(header_row + 1 + offset, column, value)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _row(
    department: object = "Quality Management System",
    number: object = "QMS-001",
    revision: object = "New",
    document_type: object = "SOP",
    title: object = "Quality procedure",
    owner: object = "Pat Owner",
    effective: object = dt.datetime(2026, 1, 15),
    frequency: object = "Annually",
    due: object = dt.datetime(2027, 1, 15),
    review_status: object = '=IF(I2="","", "On Track")',
    status: object = "Active",
    notes: object = None,
) -> list[object]:
    return [
        department,
        number,
        revision,
        document_type,
        title,
        owner,
        effective,
        frequency,
        due,
        review_status,
        status,
        notes,
    ]


def _preview(content: bytes, **kwargs: object):
    return preview_workbook(
        content,
        departments=DEPARTMENTS,
        classifications=CLASSIFICATIONS,
        register=kwargs.get("register", []),  # type: ignore[arg-type]
        options=kwargs.get("options"),  # type: ignore[arg-type]
    )


def test_merged_department_cells_fill_every_row() -> None:
    content = _workbook(
        [
            _row(department="Maintenance ", number="MANT-IE-001"),
            _row(department=None, number="MANT-IE-002"),
            _row(department=None, number="MANT-IE-003"),
        ]
    )
    workbook = load_workbook(io.BytesIO(content))
    sheet = workbook.active
    sheet.merge_cells("A2:A4")
    buffer = io.BytesIO()
    workbook.save(buffer)

    preview = _preview(buffer.getvalue())
    assert preview.persisted is False
    departments = [row.workbook_department for row in preview.rows]
    assert departments == ["Maintenance", "Maintenance", "Maintenance"]
    assert {row.department_code for row in preview.rows} == {"MAINT"}
    assert {row.classification_code for row in preview.rows} == {"MANT"}
    assert {row.detected_prefix for row in preview.rows} == {"MANT"}
    assert all(row.mapping_status == "mapped" for row in preview.rows)


def test_blank_department_cells_continue_the_group() -> None:
    preview = _preview(
        _workbook(
            [
                _row(department="Customer Service", number="CSR-001"),
                _row(department=None, number="CSR-002"),
            ]
        )
    )
    departments = [row.workbook_department for row in preview.rows]
    assert departments == ["Customer Service", "Customer Service"]
    assert {row.department_code for row in preview.rows} == {"CSR"}
    assert {row.classification_code for row in preview.rows} == {"CSR"}
    assert all(row.mapping_status == "mapped" for row in preview.rows)


def test_duplicate_document_numbers_are_not_new_documents() -> None:
    preview = _preview(
        _workbook(
            [
                _row(number="QMS-009"),
                _row(number="qms-009", title="Second copy"),
            ]
        )
    )
    assert [row.disposition for row in preview.rows] == [
        "duplicate_in_workbook",
        "duplicate_in_workbook",
    ]
    assert preview.summary.potential_duplicates == 2
    assert preview.summary.valid_records == 0


def test_register_match_is_a_potential_update_without_overwriting() -> None:
    preview = _preview(
        _workbook([_row(number="QMS-001")]),
        register=[RegisterMatch(44, 2, "sop", "qms-001", "quality procedure")],
    )
    row = preview.rows[0]
    assert row.department_code == "QUAL"
    assert row.disposition == "potential_update"
    assert row.matched_document_id == 44
    assert row.matches_register is True
    assert preview.persisted is False


def test_invalid_dates_text_revisions_and_supported_frequencies() -> None:
    preview = _preview(
        _workbook(
            [
                _row(revision="New", effective="12/30/2025", frequency="3 years", due="12/30/2028"),
                _row(
                    number="QMS-002",
                    effective="not-a-date",
                    due="2026-06-01",
                    frequency="Annually",
                ),
                _row(
                    number="QMS-003",
                    frequency="Biannually",
                    due=dt.datetime(2026, 6, 1),
                ),
            ]
        )
    )
    annual = preview.rows[0]
    assert annual.revision == "New"
    assert annual.review_frequency_days == 3
    assert annual.review_frequency_unit == "years"
    assert annual.due_next == dt.date(2028, 12, 30)
    assert annual.effective_date == dt.date(2025, 12, 30)
    assert "schedule_inconsistent" not in {item.code for item in annual.warnings}
    assert any(item.code == "invalid_effective_date" for item in preview.rows[1].warnings)
    biannual = preview.rows[2]
    assert biannual.review_frequency_days is None
    assert any(item.code == "frequency_confirmation_required" for item in biannual.warnings)
    assert preview.summary.frequency_exceptions == 1


def test_schedule_inconsistency_preserves_the_workbook_due_date() -> None:
    preview = _preview(
        _workbook(
            [
                _row(
                    effective=dt.datetime(2026, 1, 1),
                    frequency="Annually",
                    due=dt.datetime(2026, 6, 1),
                )
            ]
        )
    )
    row = preview.rows[0]
    assert row.due_next == dt.date(2026, 6, 1)
    assert any(item.code == "schedule_inconsistent" for item in row.warnings)
    assert row.disposition == "manual_review"


def test_missing_owner_placeholder_number_and_unsupported_type() -> None:
    preview = _preview(
        _workbook(
            [
                _row(owner=None, number="TBD", document_type="Brochure"),
            ]
        )
    )
    codes = {item.code for item in preview.rows[0].warnings}
    assert {"missing_owner", "missing_document_number", "unsupported_document_type"} <= codes
    assert preview.rows[0].disposition == "manual_review"
    assert preview.summary.missing_required == 1


def test_na_nonstandard_numbers_are_preserved_not_rejected() -> None:
    preview = _preview(
        _workbook(
            [
                _row(
                    department="Quality Control (Lab)",
                    number="N/A",
                    document_type="Policy",
                    title="Integrated Health, Safety, Environmental, and Quality Policy",
                ),
                _row(
                    department="Safety Management System",
                    number="N/A",
                    document_type="Form",
                    title="LCY Accountability Log",
                ),
            ]
        )
    )
    assert preview.summary.nonstandard_numbers == 2
    assert preview.summary.missing_required == 0
    assert [row.document_number for row in preview.rows] == ["N/A", "N/A"]
    assert all(row.nonstandard_document_number for row in preview.rows)
    assert all(row.detected_prefix is None for row in preview.rows)
    assert {row.department_code for row in preview.rows} == {"LAB", "SAFE"}
    assert all(
        any(item.code == "nonstandard_document_number" for item in row.warnings)
        for row in preview.rows
    )
    assert all(
        any(item.code == "mapping_approval_required" for item in row.warnings)
        for row in preview.rows
    )
    assert "missing_document_number" not in {
        item.code for row in preview.rows for item in row.warnings
    }


def test_na_duplicate_detection_uses_title() -> None:
    preview = _preview(
        _workbook(
            [
                _row(
                    department="Quality Control (Lab)",
                    number="N/A",
                    document_type="Policy",
                    title="Same Policy Title",
                ),
                _row(
                    department="Quality Control (Lab)",
                    number="n/a",
                    document_type="Policy",
                    title="Same Policy Title",
                ),
            ]
        )
    )
    assert [row.disposition for row in preview.rows] == [
        "duplicate_in_workbook",
        "duplicate_in_workbook",
    ]


def test_gen_classification_override_for_nonstandard_number() -> None:
    preview = _preview(
        _workbook(
            [
                _row(
                    department="Quality Control (Lab)",
                    number="N/A",
                    document_type="Policy",
                    title="Policy Without Prefix",
                )
            ]
        ),
        options=ImportPreviewOptions(classification_overrides={"2": 20}),
    )
    row = preview.rows[0]
    assert row.classification_code == "GEN"
    assert "mapping_approval_required" not in {item.code for item in row.warnings}
    assert any(item.code == "nonstandard_document_number" for item in row.warnings)


def test_formula_cells_are_not_evaluated() -> None:
    preview = _preview(_workbook([_row(effective="=DATE(2026,1,15)", due="=E2+365")]))
    encoded = preview.model_dump_json()
    assert "DATE" not in encoded
    assert "=E2" not in encoded
    assert any(item.code == "formula_column_ignored" for item in preview.notices)
    assert any(item.code == "formula_ignored" for item in preview.rows[0].warnings)
    assert preview.rows[0].effective_date is None
    assert preview.rows[0].due_next is None


def test_all_ten_approved_prefix_mappings() -> None:
    cases = [
        ("Customer Service", "CSR-001", "CSR", "CSR", "CSR"),
        ("Environmental Management System", "EMS-001", "EMS", "ENV", "EMS"),
        ("Maintenance", "MANT-IE-001", "MANT", "MAINT", "MANT"),
        ("Quality Control (Lab)", "LAB-001", "LAB", "LAB", "LAB"),
        ("Process Safety Management", "PSM-001", "PSM", "SAFE", "PSM"),
        ("Quality Management System", "QMS-001", "QMS", "QUAL", "QMS"),
        ("Raw Material Specification", "RMS-001", "RMS", "QUAL", "RMS"),
        ("Safety Management System", "SMS-001", "SMS", "SAFE", "SMS"),
        ("Technical Service", "TS-001", "TS", "ENG", "TS"),
        ("Warehouse", "WHS-001", "WHS", "LOG", "WHS"),
    ]
    preview = _preview(
        _workbook([_row(department=department, number=number) for department, number, *_ in cases])
    )
    assert [
        (
            row.detected_prefix,
            row.department_code,
            row.classification_code,
            row.mapping_status,
        )
        for row in preview.rows
    ] == [(prefix, dept, classification, "mapped") for _, _, prefix, dept, classification in cases]


def test_maint_document_prefix_is_rejected() -> None:
    preview = _preview(_workbook([_row(department="Maintenance", number="MAINT-001")]))
    row = preview.rows[0]
    assert row.detected_prefix == "MAINT"
    assert any(item.code == "unexpected_maintenance_prefix" for item in row.warnings)
    assert row.disposition == "manual_review"
    assert row.classification_code != "MANT"


def test_conflicting_department_and_prefix_require_review() -> None:
    preview = _preview(
        _workbook(
            [
                _row(
                    department="Process Safety Management",
                    number="LAB-900",
                )
            ]
        )
    )
    row = preview.rows[0]
    assert row.workbook_department == "Process Safety Management"
    assert row.detected_prefix == "LAB"
    assert row.department_code == "LAB"
    assert row.classification_code == "LAB"
    assert row.mapping_status == "conflict"
    assert any(item.code == "mapping_conflict" for item in row.warnings)
    assert row.disposition == "manual_review"


def test_unknown_prefix_is_flagged() -> None:
    preview = _preview(
        _workbook([_row(department="Integrated Management System", number="IMS-001")])
    )
    row = preview.rows[0]
    assert row.detected_prefix == "IMS"
    assert any(item.code == "unknown_prefix" for item in row.warnings)
    assert row.disposition == "manual_review"


def test_administrator_can_correct_department_and_classification() -> None:
    content = _workbook(
        [_row(department="Customer Service", number="CSR-001")],
        header_row=1,
    )
    corrected = _preview(
        content,
        options=ImportPreviewOptions(
            department_overrides={"Customer Service": "QUAL"},
            classification_overrides={"2": 1},
        ),
    )
    row = corrected.rows[0]
    assert row.excel_row == 2
    assert row.department_code == "QUAL"
    assert row.department_mapping == "override"
    assert row.mapping_status == "override"
    assert row.classification_code == "CTRL"
    assert "unmapped_department" not in {item.code for item in row.warnings}


def test_row_resolution_department_override_revalidates() -> None:
    content = _workbook([_row(department="Unknown Group", number="XYZ-001")])
    before = _preview(content)
    assert before.rows[0].resolution_status == "unresolved"
    assert before.rows[0].import_ready is False
    after = _preview(
        content,
        options=ImportPreviewOptions(
            row_resolutions={
                "2": ImportRowResolution(
                    department_code="QUAL",
                    classification_id=15,
                    reason="Mapped unknown prefix group to Quality.",
                )
            }
        ),
    )
    row = after.rows[0]
    assert row.department_code == "QUAL"
    assert row.classification_code == "QMS"
    assert row.mapping_status == "override"
    assert "unmapped_department" not in {item.code for item in row.warnings}
    assert "unknown_prefix" not in {item.code for item in row.warnings}
    assert row.resolution_status == "resolved"
    assert row.import_ready is True
    assert row.resolution_reason == "Mapped unknown prefix group to Quality."
    assert "department" in row.resolved_fields
    assert after.summary.resolved_exceptions == 1
    assert after.summary.unresolved_exceptions == 0


def test_row_resolution_classification_and_na_acknowledgment() -> None:
    content = _workbook(
        [
            _row(
                department="Quality Control (Lab)",
                number="N/A",
                document_type="Policy",
                title="Policy Without Prefix",
            )
        ]
    )
    before = _preview(content)
    assert before.rows[0].import_ready is False
    assert "Nonstandard number" in before.rows[0].exception_types
    after = _preview(
        content,
        options=ImportPreviewOptions(
            row_resolutions={
                "2": ImportRowResolution(
                    classification_id=20,
                    acknowledge_nonstandard=True,
                    reason="Confirmed N/A with GEN.",
                )
            }
        ),
    )
    row = after.rows[0]
    assert row.classification_code == "GEN"
    assert row.import_ready is True
    assert row.resolution_status == "resolved"
    assert any(item.code == "nonstandard_document_number" for item in row.warnings)
    assert "mapping_approval_required" not in {item.code for item in row.warnings}
    assert "nonstandard" in row.resolved_fields


def test_row_resolution_frequency_confirmation() -> None:
    content = _workbook([_row(frequency="Biannually")])
    before = _preview(content)
    assert any(item.code == "frequency_confirmation_required" for item in before.rows[0].warnings)
    after = _preview(
        content,
        options=ImportPreviewOptions(
            row_resolutions={
                "2": ImportRowResolution(
                    review_frequency_days=6,
                    review_frequency_unit="months",
                    confirm_frequency=True,
                    due_next=dt.date(2026, 7, 15),
                    reason="Biannual means twice per year.",
                )
            }
        ),
    )
    row = after.rows[0]
    assert row.review_frequency_days == 6
    assert row.review_frequency_unit == "months"
    assert row.due_next == dt.date(2026, 7, 15)
    assert "frequency_confirmation_required" not in {item.code for item in row.warnings}
    assert "schedule_inconsistent" not in {item.code for item in row.warnings}
    assert row.import_ready is True
    assert row.resolution_status == "resolved"


def test_row_resolution_accept_metadata_exceptions_keeps_due_date() -> None:
    due = dt.date(2027, 3, 1)
    content = _workbook(
        [
            _row(
                frequency="Biannually",
                due=dt.datetime(2027, 3, 1),
                status=None,
            )
        ]
    )
    before = _preview(content)
    codes_before = {item.code for item in before.rows[0].warnings}
    assert "frequency_confirmation_required" in codes_before
    assert "missing_status" in codes_before
    assert before.rows[0].import_ready is False
    after = _preview(
        content,
        options=ImportPreviewOptions(
            row_resolutions={
                "2": ImportRowResolution(
                    accept_metadata_exceptions=True,
                    reason="Exception approved; leave frequency unset.",
                )
            }
        ),
    )
    row = after.rows[0]
    assert row.import_ready is True
    assert row.review_frequency_days is None
    assert row.due_next == due
    assert row.status == "active"
    assert "frequency_confirmation_required" in row.metadata_issues
    assert "missing_status" in row.metadata_issues
    assert row.needs_metadata_verification is True
    assert "frequency_confirmation_required" not in {item.code for item in row.warnings}
    assert "missing_status" not in {item.code for item in row.warnings}


def test_row_resolution_schedule_correction_preserves_unrelated_warnings() -> None:
    content = _workbook([_row(frequency="Annually", due=dt.datetime(2028, 1, 15), owner=None)])
    before = _preview(content)
    codes_before = {item.code for item in before.rows[0].warnings}
    assert "schedule_inconsistent" in codes_before
    assert "missing_owner" in codes_before
    after = _preview(
        content,
        options=ImportPreviewOptions(
            row_resolutions={
                "2": ImportRowResolution(
                    due_next=dt.date(2027, 1, 15),
                    reason="Aligned next review with annual frequency.",
                )
            }
        ),
    )
    codes_after = {item.code for item in after.rows[0].warnings}
    assert "schedule_inconsistent" not in codes_after
    assert "missing_owner" in codes_after
    assert after.rows[0].import_ready is False
    assert after.rows[0].resolution_status == "unresolved"


def test_row_resolution_accepts_conflicting_prefix_mapping() -> None:
    content = _workbook([_row(department="Process Safety Management", number="LAB-900")])
    before = _preview(content)
    assert before.rows[0].mapping_status == "conflict"
    assert any(item.code == "mapping_conflict" for item in before.rows[0].warnings)
    after = _preview(
        content,
        options=ImportPreviewOptions(
            row_resolutions={
                "2": ImportRowResolution(
                    accept_proposed_mapping=True,
                    reason="Prefix LAB owns the document; workbook group was wrong.",
                )
            }
        ),
    )
    row = after.rows[0]
    assert row.department_code == "LAB"
    assert row.mapping_status == "mapped"
    assert "mapping_conflict" not in {item.code for item in row.warnings}
    assert row.import_ready is True
    assert row.resolution_status == "resolved"


def test_row_resolution_status_confirmation() -> None:
    content = _workbook([_row(status="Pending")])
    before = _preview(content)
    assert any(item.code == "unsupported_status" for item in before.rows[0].warnings)
    after = _preview(
        content,
        options=ImportPreviewOptions(
            row_resolutions={
                "2": ImportRowResolution(status="draft", reason="Pending maps to draft.")
            }
        ),
    )
    row = after.rows[0]
    assert row.status == "draft"
    assert "unsupported_status" not in {item.code for item in row.warnings}
    assert row.import_ready is True


def test_review_export_includes_resolution_decisions() -> None:
    content = _workbook([_row(department="Unknown Group", number="XYZ-009")])
    preview = _preview(
        content,
        options=ImportPreviewOptions(
            row_resolutions={
                "2": ImportRowResolution(
                    department_code="IT",
                    classification_id=4,
                    reason="Assigned to IT.",
                )
            }
        ),
    )
    report = render_review_export(preview)
    sheet = load_workbook(io.BytesIO(report)).active
    headers = [cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
    assert "Resolution Status" in headers
    assert "Resolution Reason" in headers
    assert "Import Ready" in headers
    values = [
        cell.value
        for row in sheet.iter_rows(min_row=2)
        for cell in row
        if isinstance(cell.value, str)
    ]
    assert any("Assigned to IT." in value for value in values)
    assert all(not str(value).startswith("=") for value in values if value)


def test_additional_classification_is_not_guessed() -> None:
    workbook = Workbook()
    sheet = workbook.active
    for column, header in enumerate(
        [
            "Department",
            "Document Number",
            "Revision Number",
            "Document Type",
            "Document Name",
            "Owner",
            "Classification",
        ],
        start=1,
    ):
        sheet.cell(1, column, header)
    values = [
        "Integrated Management System",
        "IMS-001",
        "New",
        "SOP",
        "Named",
        "Pat Owner",
        "Site Specific",
    ]
    for column, value in enumerate(values, start=1):
        sheet.cell(2, column, value)
    buffer = io.BytesIO()
    workbook.save(buffer)
    preview = _preview(buffer.getvalue())
    assert preview.rows[0].classification_id is None
    assert any(item.code == "classification_unmapped" for item in preview.rows[0].warnings)


def test_empty_and_malformed_workbooks_are_rejected() -> None:
    empty = _workbook([])
    with pytest.raises(Exception) as blank:
        _preview(empty)
    assert blank.value.error == "empty_workbook"  # type: ignore[attr-defined]
    with pytest.raises(Exception) as broken:
        _preview(b"this is not a workbook")
    assert broken.value.error == "malformed_workbook"  # type: ignore[attr-defined]


def test_exception_report_contains_attention_rows_and_no_formulas() -> None:
    from app.documents.import_preview import render_exception_report

    preview = _preview(_workbook([_row(owner=None), _row(number="QMS-002")]))
    report = render_exception_report(preview)
    sheet = load_workbook(io.BytesIO(report)).active
    values = [
        cell.value for row in sheet.iter_rows() for cell in row if isinstance(cell.value, str)
    ]
    assert any(value == "Requires manual review" for value in values)
    assert any(value == "Detected Prefix" for value in values)
    assert all(not value.startswith("=") for value in values)


def test_seed_catalogs_preserve_foundation_and_add_prefix_rows() -> None:
    from app.documents.reference import (
        CLASSIFICATIONS,
        DEPARTMENTS,
        DOCUMENT_PREFIX_MAP,
        GENERAL_CLASSIFICATION,
        NONSTANDARD_DOCUMENT_NUMBERS,
        PREFIX_CLASSIFICATIONS,
        PREFIX_DEPARTMENTS,
    )

    assert [code for code, _, _ in DEPARTMENTS] == [
        "PROD",
        "QUAL",
        "MAINT",
        "ENV",
        "LAB",
        "SAFE",
        "ENG",
        "IT",
    ]
    assert [code for code, _, _ in CLASSIFICATIONS] == ["CTRL", "REF", "EXT", "INFO"]
    assert [code for code, _, _ in PREFIX_DEPARTMENTS] == ["CSR", "LOG"]
    assert [code for code, _, _ in PREFIX_CLASSIFICATIONS] == list(DOCUMENT_PREFIX_MAP)
    assert GENERAL_CLASSIFICATION[0] == "GEN"
    assert "n/a" in NONSTANDARD_DOCUMENT_NUMBERS
    assert "MAINT" not in DOCUMENT_PREFIX_MAP
    assert DOCUMENT_PREFIX_MAP["MANT"] == ("MANT", "MAINT")
    assert DOCUMENT_PREFIX_MAP["IMS"] == ("IMS", "QUAL")
    assert "IMS" in {code for code, _, _ in PREFIX_CLASSIFICATIONS}


def _upload(content: bytes, name: str = "list.xlsx", **extra: object) -> dict[str, object]:
    return {
        "fileName": name,
        "fileBase64": base64.b64encode(content).decode("ascii"),
        **extra,
    }


def test_import_permission_is_required() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/documents/imports/preview",
            json=_upload(_workbook([_row()])),
            headers=HEADERS,
        )
        exceptions = client.post(
            "/api/v1/documents/imports/preview/exceptions",
            json=_upload(_workbook([_row()])),
            headers=HEADERS,
        )
        review = client.post(
            "/api/v1/documents/imports/preview/review-export",
            json=_upload(_workbook([_row()])),
            headers=HEADERS,
        )
    assert response.status_code == 403
    assert exceptions.status_code == 403
    assert review.status_code == 403
    app.dependency_overrides.clear()


def test_upload_rejects_the_wrong_file_type() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_IMPORT)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/documents/imports/preview",
            json=_upload(b"a,b\n", name="list.csv"),
            headers=HEADERS,
        )
    assert response.status_code == 422
    assert response.json()["detail"]["error"] == "file_type"
    app.dependency_overrides.clear()


@pytest.fixture
def connection(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture
def maker(connection: Connection) -> sessionmaker[Session]:
    return sessionmaker(bind=connection, join_transaction_mode="create_savepoint")


@pytest.fixture
def db_session(maker: sessionmaker[Session]) -> Iterator[Session]:
    session = maker()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def app(maker: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    application = create_app()
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(module, "get_sessionmaker"):
            monkeypatch.setattr(module, "get_sessionmaker", lambda m=maker: m)
    application.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, environment="test", session_cookie_secure=False
    )
    return application


@requires_postgres
def test_preview_does_not_write_and_flags_an_existing_document(
    app: FastAPI, db_session: Session
) -> None:
    from app.documents.models import Department

    before = db_session.scalar(select(func.count()).select_from(ControlledDocument))
    department = db_session.scalar(select(Department).where(Department.code == "QUAL"))
    assert department is not None
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_IMPORT)
    content = _workbook(
        [
            _row(
                department="Quality Management System",
                number="QMS-100",
                title="Existing",
            )
        ]
    )
    created = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="QMS-100",
            title="Existing",
            department_id=department.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Existing Owner",
        ),
        Actor(ACTOR_ID, dt.datetime.now(dt.UTC)),
    )
    db_session.commit()
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/documents/imports/preview",
            json=_upload(content, name="QMS-001-1.xlsx"),
            headers=HEADERS,
        )
        rejected = client.post(
            "/api/v1/documents/imports/preview",
            json=_upload(b"not excel", name="notes.txt"),
            headers=HEADERS,
        )
    assert response.status_code == 200
    body = response.json()
    assert body["persisted"] is False
    assert body["summary"]["totalRows"] == 1
    assert body["rows"][0]["disposition"] == "potential_update"
    assert body["rows"][0]["matchedDocumentId"] == created.id
    assert rejected.status_code == 422
    after = db_session.scalar(select(func.count()).select_from(ControlledDocument))
    assert after == before + 1


@requires_postgres
def test_gen_classification_is_available_and_existing_preserved(
    db_session: Session,
) -> None:
    from app.documents.classification_service import list_classification_reference
    from app.documents.models import DocumentClassification

    codes = {row.code: row for row in db_session.scalars(select(DocumentClassification))}
    assert {"CTRL", "REF", "EXT", "INFO", "QMS", "MANT", "GEN"} <= set(codes)
    assert codes["GEN"].name == "General / Unclassified"
    assert codes["GEN"].description is not None
    assert "not-yet-classified" in codes["GEN"].description
    reference = list_classification_reference(db_session)
    assert any(row.code == "GEN" and row.active for row in reference.classifications)


@requires_postgres
def test_multiple_na_documents_allowed_with_distinct_titles(
    db_session: Session,
) -> None:
    from app.documents.models import Department, DocumentClassification
    from app.documents.register_service import DocumentRuleError

    lab = db_session.scalar(select(Department).where(Department.code == "LAB"))
    safe = db_session.scalar(select(Department).where(Department.code == "SAFE"))
    gen = db_session.scalar(
        select(DocumentClassification).where(DocumentClassification.code == "GEN")
    )
    assert lab is not None and safe is not None and gen is not None
    actor = Actor(ACTOR_ID, dt.datetime.now(dt.UTC))

    first = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="N/A",
            title="Integrated Health, Safety, Environmental, and Quality Policy",
            department_id=lab.id,
            document_type="policy",
            classification_id=gen.id,
            revision="New",
            review_frequency_days=1,
            review_frequency_unit="years",
            document_owner="Jennifer",
        ),
        actor,
    )
    second = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="N/A",
            title="LCY Accountability Log",
            department_id=safe.id,
            document_type="form",
            classification_id=gen.id,
            revision="New",
            review_frequency_days=1,
            review_frequency_unit="years",
            document_owner="Jennifer",
        ),
        actor,
    )
    db_session.commit()
    assert first.document_number == "N/A"
    assert second.document_number == "N/A"
    assert first.id != second.id

    with pytest.raises(DocumentRuleError) as duplicate:
        create_controlled_document(
            db_session,
            ControlledDocumentCreate(
                document_number="N/A",
                title="Integrated Health, Safety, Environmental, and Quality Policy",
                department_id=lab.id,
                document_type="policy",
                classification_id=gen.id,
                revision="New",
                review_frequency_days=365,
                document_owner="Jennifer",
            ),
            actor,
        )
    assert duplicate.value.error == "document_number_duplicate"
    db_session.rollback()

    create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="QMS-777",
            title="First",
            department_id=lab.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            document_owner="Jennifer",
        ),
        actor,
    )
    db_session.commit()
    with pytest.raises(DocumentRuleError) as standard:
        create_controlled_document(
            db_session,
            ControlledDocumentCreate(
                document_number="QMS-777",
                title="Second",
                department_id=lab.id,
                document_type="sop",
                revision="1",
                review_frequency_days=365,
                document_owner="Jennifer",
            ),
            actor,
        )
    assert standard.value.error == "document_number_duplicate"
