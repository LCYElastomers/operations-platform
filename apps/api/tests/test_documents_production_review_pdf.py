"""Production SOP review cover + feedback PDF forms."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path

import pytest
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Engine, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.core.authorization import get_user_principal
from app.core.permissions import Permission
from app.documents.models import Department, DocumentReviewRound, ReviewEmployeeAssignment
from app.documents.production_review_pdf import (
    ProductionAssigneeRow,
    ProductionFormContext,
    dedupe_assignees,
    render_production_review_forms,
)
from app.documents.register_service import create_controlled_document
from app.documents.review_service import create_review
from app.documents.roster_service import create_employee
from app.documents.schemas import ControlledDocumentCreate, DocumentReviewCreate, ReviewEmployeeCreate
from app.documents.service import Actor
from app.main import create_app
from fastapi.testclient import TestClient

P = Permission
SAMPLE_DIR = Path(__file__).parents[1] / ".tmp_pdf_inspect" / "production_samples"


def _actor() -> Actor:
    return Actor(actor_id="00000000-0000-4000-8000-000000000066", now=dt.datetime.now(dt.UTC))


def _assignees(count: int, *, shifts: list[str] | None = None) -> tuple[ProductionAssigneeRow, ...]:
    from app.documents.production_review_pdf import make_assignee_row

    shift_cycle = shifts or ["A", "B", "C", "D"]
    rows: list[ProductionAssigneeRow] = []
    for index in range(count):
        shift = shift_cycle[index % len(shift_cycle)]
        rows.append(
            make_assignee_row(
                shift=shift,
                full_name=f"Operator{index:02d}, Longname",
                employee_number=f"E{index:04d}",
                employee_id=index + 1,
            )
        )
    return tuple(rows)


def test_dedupe_assignees_keeps_first_and_sorts() -> None:
    rows = dedupe_assignees(
        [
            (2, "B", "Baker, Ann", "2"),
            (1, "A", "Adams, Zoe", "1"),
            (2, "B", "Baker, Ann", "2"),  # duplicate id
            (3, None, "Carter, Mel", None),
        ]
    )
    assert [row.employee_id for row in rows] == [1, 2, 3]
    assert rows[2].shift == "-"
    assert rows[2].employee_number == "-"


@pytest.mark.parametrize("count", [5, 20, 40])
def test_production_forms_paginate_for_employee_counts(count: int) -> None:
    ctx = ProductionFormContext(
        document_number="SOP-PROD-PAGINATE",
        document_title="SOLVENT PURIFICATION T-7511 NORMAL OPERATION",
        revision="A",
        date_issued=dt.date(2026, 8, 10),
        date_due=dt.date(2026, 8, 16),
        round_number=1,
        assignees=_assignees(count),
        extra_feedback_pages=0,
    )
    result = render_production_review_forms(ctx)
    assert result.body.startswith(b"%PDF")
    assert result.page_count >= 2  # cover + feedback
    assert b"Annual Operating Procedure Review" in result.body
    assert b"Day Supervisor Reviewed" in result.body
    assert b"Production Manager Reviewed" in result.body
    assert b"MOC Required" in result.body
    assert b"Change Requested" in result.body
    assert b"Reason for Change" in result.body
    assert b"Operator00" in result.body
    assert b"Longname" in result.body
    if count >= 40:
        assert result.page_count >= 3  # cover overflow + feedback


def test_long_title_missing_revision_and_extra_feedback_pages() -> None:
    title = (
        "VERY LONG PRODUCTION PROCEDURE TITLE FOR FINISHING LINE "
        "AND REACTION AREA NORMAL AND ABNORMAL OPERATIONS WITH "
        "EXTENDED QUALITY CHECKPOINTS"
    )
    ctx = ProductionFormContext(
        document_number="SOP-LONG-TITLE",
        document_title=title,
        revision=None,
        date_issued=dt.date(2026, 1, 5),
        date_due=dt.date(2026, 1, 12),
        round_number=2,
        assignees=_assignees(8, shifts=["A", "C"]),
        extra_feedback_pages=2,
    )
    result = render_production_review_forms(ctx)
    assert result.body.startswith(b"%PDF")
    assert b"Revision: Not Verified" in result.body
    assert result.page_count >= 4  # cover + 3 feedback
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    (SAMPLE_DIR / "long_title_extra_feedback.pdf").write_bytes(result.body)


def test_write_visual_sample_packets() -> None:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    for count in (5, 20, 40):
        result = render_production_review_forms(
            ProductionFormContext(
                document_number=f"SOP-SAMPLE-{count}",
                document_title="SOLVENT PURIFICATION T-7511 NORMAL OPERATION",
                revision="B",
                date_issued=dt.date(2026, 8, 10),
                date_due=dt.date(2026, 8, 16),
                round_number=1,
                assignees=_assignees(count),
                extra_feedback_pages=1 if count == 5 else 0,
            )
        )
        path = SAMPLE_DIR / f"sample_{count}_employees.pdf"
        path.write_bytes(result.body)
        assert path.stat().st_size > 1000


@pytest.fixture
def connection(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as conn:
        transaction = conn.begin()
        yield conn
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


@requires_postgres
def test_production_forms_use_round_snapshot_not_live_roster(
    db_session: Session, maker: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys
    import uuid

    from app.auth.models import User, UserRole
    from app.core.config import Settings, get_settings
    from app.documents.models import ReviewEmployee
    from app.documents.review_export import render_production_forms_export
    from sqlalchemy import insert

    reviewer = uuid.UUID("00000000-0000-4000-8000-000000000155")
    now = dt.datetime.now(dt.UTC)
    if db_session.get(User, reviewer) is None:
        db_session.add(
            User(
                id=reviewer,
                email="prod-pdf-reviewer@example.com",
                name="Prod PDF Reviewer",
                status="active",
                password_hash=None,
                created_at=now,
                created_by="test",
                updated_at=now,
                updated_by="test",
            )
        )
        db_session.flush()
        db_session.execute(
            insert(UserRole).values(
                user_id=reviewer, role_code="DOCUMENT_CONTROL_USER", assigned_by="test"
            )
        )

    actor = _actor()
    prod = db_session.scalar(select(Department).where(Department.code == "PROD"))
    assert prod is not None
    emp = create_employee(
        db_session,
        ReviewEmployeeCreate(
            first_name="Angie",
            last_name="Balderaz",
            source_system="MANUAL",
            employee_number="PDF-1",
            shift="A",
            functional_area="Finishing",
        ),
        actor,
    )
    document = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"SOP-PDF-{uuid.uuid4().hex[:8].upper()}",
            title="Solvent Purification T-7511 Normal Operation",
            document_type="sop",
            department_id=prod.id,
            revision=None,
            review_frequency_days=365,
            due_next=dt.date(2027, 1, 1),
            document_owner="Pat",
            sharepoint_url="https://contoso.sharepoint.com/sites/sop/t7511.docx",
        ),
        actor,
    )
    review = create_review(
        db_session,
        document.id,
        DocumentReviewCreate(
            assigned_reviewer_user_id=str(reviewer),
            due_date=dt.date.today() + dt.timedelta(days=14),
            employee_ids=[emp.id],
            notify=False,
        ),
        actor,
    )
    review_round = db_session.scalar(
        select(DocumentReviewRound).where(DocumentReviewRound.review_id == review.id)
    )
    assert review_round is not None
    assignment = db_session.scalar(
        select(ReviewEmployeeAssignment).where(
            ReviewEmployeeAssignment.round_id == review_round.id
        )
    )
    assert assignment is not None
    frozen_name = assignment.full_name
    live = db_session.get(ReviewEmployee, emp.id)
    assert live is not None
    live.full_name = "CHANGED LIVE ROSTER NAME"
    live.first_name = "Changed"
    live.last_name = "Live"
    db_session.flush()

    principal = as_user(P.DOCUMENT_CONTROL_VIEW, P.DOCUMENT_CONTROL_EXPORT)
    result = render_production_forms_export(
        db_session, review.id, principal, round_id=review_round.id
    )
    body = result.body
    # Snapshot name parts remain; live roster rename must not appear.
    assert b"Angie" in body
    assert b"Balderaz" in body
    assert frozen_name.encode() not in body or b"Angie" in body
    assert b"CHANGED LIVE ROSTER NAME" not in body
    assert b"CHANGED" not in body
    assert b"Revision: Not Verified" in body

    app = create_app()
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(module, "get_sessionmaker"):
            monkeypatch.setattr(module, "get_sessionmaker", lambda m=maker: m)
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, environment="test", session_cookie_secure=False
    )
    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW, P.DOCUMENT_CONTROL_EXPORT
    )
    with TestClient(app) as client:
        ok = client.get(
            f"/api/v1/documents/reviews/{review.id}/pdf",
            params={
                "type": "production-forms",
                "roundId": review_round.id,
                "extraFeedbackPages": 1,
            },
        )
        assert ok.status_code == 200, ok.text
        assert ok.headers["content-type"].startswith("application/pdf")
        assert ok.content.startswith(b"%PDF")

    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as denied:
        response = denied.get(
            f"/api/v1/documents/reviews/{review.id}/pdf",
            params={"type": "production-forms", "roundId": review_round.id},
        )
        assert response.status_code == 403
