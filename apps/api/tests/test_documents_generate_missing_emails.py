"""Generate Missing Emails preview/apply, verification, and notify eligibility."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from postgres_support import requires_postgres
from sqlalchemy import Engine, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.documents.assignment_notifications import confirm_assignments_and_notify
from app.documents.models import (
    Department,
    DocumentReviewRound,
    ReviewEmployee,
    ReviewEmployeeAssignment,
)
from app.documents.register_service import create_controlled_document
from app.documents.review_service import create_review
from app.documents.roster_service import (
    apply_generated_emails,
    create_employee,
    preview_generate_missing_emails,
    verify_employee_email,
)
from app.documents.schemas import (
    ControlledDocumentCreate,
    DocumentReviewCreate,
    GenerateMissingEmailApplyItemIn,
    GenerateMissingEmailsApplyIn,
    ReviewEmployeeCreate,
)
from app.documents.service import Actor

VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION_0040 = next(VERSIONS.glob("*-0040_document_control_generated_emails.py"))
REVIEWER_ID = "00000000-0000-4000-8000-000000000188"


def test_migration_0040_is_additive() -> None:
    source = MIGRATION_0040.read_text(encoding="utf-8")
    assert 'revision: str = "0040"' in source
    assert 'down_revision: str | Sequence[str] | None = "0039"' in source
    assert "generated" in source
    assert "email_verified" in source
    assert "skipped_unverified_email" in source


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


def _actor() -> Actor:
    return Actor(actor_id="00000000-0000-4000-8000-000000000088", now=dt.datetime.now(dt.UTC))


def _ensure_reviewer(db: Session) -> None:
    from sqlalchemy import insert

    from app.auth.models import User, UserRole

    user_uuid = uuid.UUID(REVIEWER_ID)
    now = dt.datetime.now(dt.UTC)
    if db.get(User, user_uuid) is None:
        db.add(
            User(
                id=user_uuid,
                email=f"gen-notify-{user_uuid.hex[:8]}@example.com",
                name="Gen Notify Reviewer",
                status="active",
                password_hash=None,
                created_at=now,
                created_by="test",
                updated_at=now,
                updated_by="test",
            )
        )
        db.flush()
    already = db.scalar(
        select(UserRole.user_id).where(
            UserRole.user_id == user_uuid, UserRole.role_code == "DOCUMENT_CONTROL_USER"
        )
    )
    if already is None:
        db.execute(
            insert(UserRole).values(
                user_id=user_uuid, role_code="DOCUMENT_CONTROL_USER", assigned_by="test"
            )
        )
        db.flush()


@requires_postgres
def test_preview_and_apply_preserves_identity_and_skips_existing(
    db_session: Session,
) -> None:
    actor = _actor()
    missing = create_employee(
        db_session,
        ReviewEmployeeCreate(
            first_name="Steven",
            last_name="Ripkowski",
            source_system="MANUAL",
            employee_number=f"GEN-{uuid.uuid4().hex[:6]}",
            shift="A",
            functional_area="Finishing",
        ),
        actor,
    )
    imported = create_employee(
        db_session,
        ReviewEmployeeCreate(
            first_name="Ada",
            last_name="Lovelace",
            source_system="MANUAL",
            email="ada.lovelace@lcygroup.com",
            employee_number=f"GEN-{uuid.uuid4().hex[:6]}",
        ),
        actor,
    )
    ambiguous = create_employee(
        db_session,
        ReviewEmployeeCreate(
            first_name="Marianne W.",
            last_name="Anderson",
            source_system="MANUAL",
            employee_number=f"GEN-{uuid.uuid4().hex[:6]}",
        ),
        actor,
    )
    db_session.flush()

    public_id = missing.employee_id
    external = db_session.get(ReviewEmployee, missing.id)
    assert external is not None
    external.external_source_id = f"oh-preserve-{uuid.uuid4().hex[:8]}"
    external.source_system = "OPERATORHUB"
    db_session.flush()
    preserved_external = external.external_source_id

    preview = preview_generate_missing_emails(db_session)
    by_id = {row.employee_id: row for row in preview.rows}
    assert missing.id in by_id
    assert by_id[missing.id].selectable is True
    assert by_id[missing.id].proposed_email == "steven.ripkowski@lcygroup.com"
    assert ambiguous.id in by_id
    assert by_id[ambiguous.id].validation_status == "ambiguous"
    assert by_id[ambiguous.id].selectable is False
    assert imported.id not in by_id

    result = apply_generated_emails(
        db_session,
        GenerateMissingEmailsApplyIn(
            items=[
                GenerateMissingEmailApplyItemIn(
                    employee_id=missing.id,
                    email="steven.ripkowski@lcygroup.com",
                ),
                GenerateMissingEmailApplyItemIn(
                    employee_id=ambiguous.id,
                    email="marianne.anderson@lcygroup.com",
                ),
            ]
        ),
        actor,
    )
    assert result.applied_count == 2
    db_session.flush()

    refreshed = db_session.get(ReviewEmployee, missing.id)
    assert refreshed is not None
    assert refreshed.email == "steven.ripkowski@lcygroup.com"
    assert refreshed.email_origin == "generated"
    assert refreshed.email_verified is False
    assert refreshed.employee_id == public_id
    assert refreshed.external_source_id == preserved_external
    assert refreshed.source_system == "OPERATORHUB"
    assert refreshed.shift == "A"
    assert refreshed.functional_area == "Finishing"

    again = apply_generated_emails(
        db_session,
        GenerateMissingEmailsApplyIn(
            items=[
                GenerateMissingEmailApplyItemIn(
                    employee_id=imported.id,
                    email="overwrite.attempt@lcygroup.com",
                )
            ]
        ),
        actor,
    )
    assert again.applied_count == 0
    assert again.results[0].outcome == "skipped_has_email"
    kept = db_session.get(ReviewEmployee, imported.id)
    assert kept is not None
    assert kept.email == "ada.lovelace@lcygroup.com"
    assert kept.email_origin == "manual"

    preview2 = preview_generate_missing_emails(db_session)
    ids2 = {row.employee_id for row in preview2.rows}
    assert missing.id not in ids2
    assert ambiguous.id not in ids2


@requires_postgres
def test_verify_and_unverified_generated_skipped_on_notify(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.documents.assignment_notifications.has_enabled_workflow",
        lambda *_a, **_k: False,
    )
    _ensure_reviewer(db_session)
    actor = _actor()
    prod = db_session.scalar(select(Department).where(Department.code == "PROD"))
    assert prod is not None

    emp = create_employee(
        db_session,
        ReviewEmployeeCreate(
            first_name="Patrick",
            last_name="O'Brien",
            source_system="MANUAL",
            employee_number=f"GEN-{uuid.uuid4().hex[:6]}",
            shift="A",
            functional_area="Finishing",
        ),
        actor,
    )
    apply_generated_emails(
        db_session,
        GenerateMissingEmailsApplyIn(
            items=[
                GenerateMissingEmailApplyItemIn(
                    employee_id=emp.id,
                    email="patrick.obrien@lcygroup.com",
                )
            ]
        ),
        actor,
    )
    db_session.flush()

    document = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"SOP-GEN-{uuid.uuid4().hex[:8].upper()}",
            title="Generate notify test",
            document_type="sop",
            department_id=prod.id,
            revision="A",
            review_frequency_days=365,
            due_next=dt.date(2027, 1, 1),
            document_owner="Pat",
            sharepoint_url="https://contoso.sharepoint.com/sites/sop/gen.docx",
        ),
        actor,
    )
    review = create_review(
        db_session,
        document.id,
        DocumentReviewCreate(
            assigned_reviewer_user_id=REVIEWER_ID,
            due_date=dt.date.today() + dt.timedelta(days=14),
            employee_ids=[emp.id],
            notify=False,
        ),
        actor,
    )
    review_round = db_session.scalar(
        select(DocumentReviewRound)
        .where(DocumentReviewRound.review_id == review.id)
        .order_by(DocumentReviewRound.round_number.desc())
    )
    assert review_round is not None
    assignment = db_session.scalar(
        select(ReviewEmployeeAssignment).where(
            ReviewEmployeeAssignment.review_id == review.id,
            ReviewEmployeeAssignment.round_id == review_round.id,
            ReviewEmployeeAssignment.employee_id == emp.id,
        )
    )
    assert assignment is not None

    blocked = confirm_assignments_and_notify(
        db_session,
        review_id=review.id,
        round_id=review_round.id,
        confirm=True,
        actor=actor,
    )
    assert blocked.unverified_generated_count == 1
    assert blocked.recipients[0].outcome == "skipped_unverified_email"
    assert blocked.queued_count == 0

    verified = verify_employee_email(db_session, emp.id, confirm=True, actor=actor)
    assert verified.email_verified is True
    assert verified.notification_eligible is True
    db_session.flush()

    assignment.notification_status = "not_requested"
    assignment.notification_error = None
    db_session.flush()

    allowed = confirm_assignments_and_notify(
        db_session,
        review_id=review.id,
        round_id=review_round.id,
        confirm=True,
        actor=actor,
    )
    assert allowed.unverified_generated_count == 0
    assert allowed.recipients[0].outcome == "queued"
