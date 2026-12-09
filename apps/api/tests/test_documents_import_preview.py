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
)
from app.documents.models import ControlledDocument
from app.documents.register_service import create_controlled_document
from app.documents.schemas import ControlledDocumentCreate, ImportPreviewOptions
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
]
CLASSIFICATIONS = [
    CatalogClassification(1, "CTRL", "Controlled", True),
    CatalogClassification(2, "REF", "Reference", True),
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
    department: object = "Quality",
    number: object = "SOP-1",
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
            _row(department="Maintenance ", number="MA-1"),
            _row(department=None, number="MA-2"),
            _row(department=None, number="MA-3"),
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
    assert all(row.department_mapping == "mapped" for row in preview.rows)


def test_blank_department_cells_continue_the_group() -> None:
    preview = _preview(
        _workbook(
            [
                _row(department="Customer Service", number="CSR-1"),
                _row(department=None, number="CSR-2"),
            ]
        )
    )
    departments = [row.workbook_department for row in preview.rows]
    assert departments == ["Customer Service", "Customer Service"]
    assert all(row.department_code is None for row in preview.rows)
    unmapped = all(
        any(item.code == "unmapped_department" for item in row.warnings) for row in preview.rows
    )
    assert unmapped
    assert preview.summary.department_exceptions == 2


def test_duplicate_document_numbers_are_not_new_documents() -> None:
    preview = _preview(
        _workbook([_row(number="SOP-9"), _row(number="sop-9", title="Second copy")])
    )
    assert [row.disposition for row in preview.rows] == [
        "duplicate_in_workbook",
        "duplicate_in_workbook",
    ]
    assert preview.summary.potential_duplicates == 2
    assert preview.summary.valid_records == 0


def test_register_match_is_a_potential_update_without_overwriting() -> None:
    preview = _preview(
        _workbook([_row(number="SOP-1")]),
        register=[RegisterMatch(44, 2, "sop", "sop-1")],
    )
    row = preview.rows[0]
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
                    number="SOP-2",
                    effective="not-a-date",
                    due="2026-06-01",
                    frequency="Annually",
                ),
                _row(number="SOP-3", frequency="Biannually", due=dt.datetime(2026, 6, 1)),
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
                _row(owner=None, number="N/A", document_type="Brochure"),
            ]
        )
    )
    codes = {item.code for item in preview.rows[0].warnings}
    assert {"missing_owner", "missing_document_number", "unsupported_document_type"} <= codes
    assert preview.rows[0].disposition == "manual_review"
    assert preview.summary.missing_required == 1


def test_formula_cells_are_not_evaluated() -> None:
    preview = _preview(
        _workbook([_row(effective="=DATE(2026,1,15)", due="=E2+365")])
    )
    encoded = preview.model_dump_json()
    assert "DATE" not in encoded
    assert "=E2" not in encoded
    assert any(item.code == "formula_column_ignored" for item in preview.notices)
    assert any(item.code == "formula_ignored" for item in preview.rows[0].warnings)
    assert preview.rows[0].effective_date is None
    assert preview.rows[0].due_next is None


def test_known_workbook_departments_map_and_ambiguous_ones_do_not() -> None:
    labels = [
        ("Environmental Management System", "ENV"),
        ("Maintenance", "MAINT"),
        ("Process Safety Management", "SAFE"),
        ("Quality Management System", "QUAL"),
        ("Safety Management System", "SAFE"),
        ("Customer Service", None),
        ("Integrated Management System", None),
        ("Quality Control (Lab)", None),
        ("Raw Material Specification", None),
        ("Technical Service", None),
        ("Warehouse", None),
    ]
    preview = _preview(
        _workbook(
            [
                _row(department=label, number=f"DOC-{index}")
                for index, (label, _) in enumerate(labels, start=1)
            ]
        )
    )
    assert [(row.workbook_department, row.department_code) for row in preview.rows] == labels


def test_administrator_can_correct_department_and_classification() -> None:
    content = _workbook(
        [_row(department="Customer Service", number="CSR-1")],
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
    assert row.classification_code == "CTRL"
    assert "unmapped_department" not in {item.code for item in row.warnings}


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
    values = ["Quality", "SOP-1", "New", "SOP", "Named", "Pat Owner", "Site Specific"]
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

    preview = _preview(_workbook([_row(owner=None), _row(number="SOP-2")]))
    report = render_exception_report(preview)
    sheet = load_workbook(io.BytesIO(report)).active
    values = [
        cell.value
        for row in sheet.iter_rows()
        for cell in row
        if isinstance(cell.value, str)
    ]
    assert any(value == "Requires manual review" for value in values)
    assert all(not value.startswith("=") for value in values)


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
    assert response.status_code == 403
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
    created = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number="IMP-100",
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
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_IMPORT)
    content = _workbook([_row(department="Quality", number="IMP-100", title="Existing")])
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/documents/imports/preview",
            json=_upload(
                content,
                name="QMS-001-1.xlsx",
                departmentOverrides={"Quality": "QUAL"},
            ),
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
