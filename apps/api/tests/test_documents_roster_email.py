"""Roster email field validation and OperatorHub email extract mapping."""

from __future__ import annotations

from app.documents.email_util import normalize_email
from app.documents.operatorhub_source import OperatorHubEmployeeRow


def test_operatorhub_employee_row_includes_email() -> None:
    row = OperatorHubEmployeeRow(
        id="11111111-1111-4111-8111-111111111111",
        employee_number="E1",
        first_name="Ada",
        last_name="Lovelace",
        display_name=None,
        preferred_name=None,
        email="Ada@Example.com",
        shift="A",
        team=None,
        production_area="Finishing",
        employee_type=None,
        employment_status="ACTIVE",
        job_title=None,
        title_description=None,
        department=None,
        is_active=True,
        is_archived=False,
    )
    assert normalize_email(row.email) == "ada@example.com"


def test_manual_email_preservation_rule_documented() -> None:
    # Source guard: overwriting a manually maintained email requires confirm_email_overwrite.
    from pathlib import Path

    importer = Path(__file__).parents[1] / "app" / "documents" / "operatorhub_roster_import.py"
    source = importer.read_text(encoding="utf-8")
    assert "confirm_email_overwrite" in source
    assert "email_overwrite_requires_review" in source
    assert "Never clear a roster email when OH is blank" in source
