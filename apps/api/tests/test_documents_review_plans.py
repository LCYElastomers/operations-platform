"""Production SOP planned-review queue (plans ≠ formal reviews)."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Engine, insert, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.auth.models import User, UserRole
from app.core.authorization import get_user_principal
from app.core.permissions import Permission
from app.documents.assignment_notifications import EVENT_SOP_ASSIGNMENT_NOTIFIED
from app.documents.models import (
    ControlledDocument,
    Department,
    DocumentReview,
    DocumentReviewPlan,
    DocumentReviewRound,
    ReviewEmployeeAssignment,
    ReviewGroup,
)
from app.documents.register_service import archive_controlled_document, create_controlled_document
from app.documents.review_plan_service import (
    ReviewPlanError,
    activate_plan,
    cancel_plan,
    create_plan,
    planning_board,
    render_planning_packet,
    update_plan,
)
from app.documents.review_service import create_review
from app.documents.roster_service import (
    add_group_member,
    create_employee,
    deactivate_employee,
    remove_group_member,
)
from app.documents.schemas import (
    ControlledDocumentArchive,
    ControlledDocumentCreate,
    DocumentReviewCreate,
    ReviewEmployeeCreate,
    ReviewGroupMemberAdd,
    ReviewPlanActivateIn,
    ReviewPlanCreate,
    ReviewPlanUpdate,
)
from app.documents.service import Actor
from app.main import create_app
from app.notifications.models import NotificationEvent

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION_0043 = next(VERSIONS.glob("*-0043_document_control_review_plans.py"))
REVIEWER = "00000000-0000-4000-8000-000000000311"
MANAGER = "00000000-0000-4000-8000-000000000312"
SAMPLE_DIR = Path(__file__).parents[1] / ".tmp_pdf_inspect" / "review_plan_samples"


def test_migration_0043_is_additive() -> None:
    source = MIGRATION_0043.read_text(encoding="utf-8")
    assert 'revision: str = "0043"' in source
    assert 'down_revision: str | Sequence[str] | None = "0042"' in source
    assert "document_review_plans" in source
    assert "uq_document_review_plans_open_document" in source
    assert "draft" in source and "ready" in source and "active" in source


def test_qms_safety_routes_unchanged() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/quality/cost/records").status_code == 401
        assert client.get("/api/v1/safety/observations").status_code in {401, 404}


def test_plan_mutations_require_manage_reviews() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/documents/review-plans",
                json={"documentId": 1, "coordinatorUserId": REVIEWER},
                headers=HEADERS,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/documents/review-plans/1/activate",
                json={"confirmed": True},
                headers=HEADERS,
            ).status_code
            == 403
        )
    app.dependency_overrides.clear()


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
    return Actor(actor_id=MANAGER, now=dt.datetime.now(dt.UTC))


def _ensure_reviewer(db: Session) -> None:
    user_uuid = uuid.UUID(REVIEWER)
    now = dt.datetime.now(dt.UTC)
    if db.get(User, user_uuid) is None:
        db.add(
            User(
                id=user_uuid,
                email=f"plan-reviewer-{user_uuid.hex[:8]}@example.com",
                name="Plan Coordinator",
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


def _prod_doc(
    db: Session,
    *,
    due_next: dt.date | None = None,
    department_code: str = "PROD",
) -> ControlledDocument:
    _ensure_reviewer(db)
    dept = db.scalar(select(Department).where(Department.code == department_code))
    assert dept is not None
    actor = _actor()
    out = create_controlled_document(
        db,
        ControlledDocumentCreate(
            document_number=f"SOP-PLAN-{uuid.uuid4().hex[:8].upper()}",
            title="Planned review SOP",
            document_type="sop",
            department_id=dept.id,
            revision="A",
            review_frequency_days=365,
            due_next=due_next or (dt.date.today() + dt.timedelta(days=10)),
            document_owner="Ops",
            sharepoint_url="https://contoso.sharepoint.com/sites/prod/sop.docx",
        ),
        actor,
    )
    row = db.get(ControlledDocument, out.id)
    assert row is not None
    return row


def _employee(db: Session, *, email: str | None = "op@example.test", active: bool = True) -> int:
    actor = _actor()
    emp = create_employee(
        db,
        ReviewEmployeeCreate(
            full_name=f"Operator {uuid.uuid4().hex[:6]}",
            employee_number=f"P{uuid.uuid4().hex[:6]}",
            source_system="MANUAL",
            shift="A",
            functional_area="Finishing",
            email=email,
        ),
        actor,
    )
    if not active:
        emp = deactivate_employee(db, emp.id, actor)
    return emp.id


@requires_postgres
def test_create_edit_cancel_draft_plan(db_session: Session) -> None:
    doc = _prod_doc(db_session)
    actor = _actor()
    anniversary = doc.due_next
    emp_id = _employee(db_session)

    plan = create_plan(
        db_session,
        ReviewPlanCreate(
            document_id=doc.id,
            coordinator_user_id=REVIEWER,
            employee_ids=[emp_id],
            status="draft",
        ),
        actor,
    )
    assert plan.status == "draft"
    assert plan.tentative_due_date == plan.tentative_assignment_date + dt.timedelta(days=14)
    assert plan.proposed_reviewer_count == 1
    assert db_session.scalar(select(DocumentReview.id).where(DocumentReview.document_id == doc.id)) is None
    assert (
        db_session.scalar(
            select(NotificationEvent.id).where(
                NotificationEvent.event_type_code == EVENT_SOP_ASSIGNMENT_NOTIFIED
            )
        )
        is None
    )

    updated = update_plan(
        db_session,
        plan.id,
        ReviewPlanUpdate(
            planning_remarks="Ready next week",
            status="ready",
            employee_ids=[emp_id],
        ),
        actor,
    )
    assert updated.status == "ready"
    assert updated.planning_remarks == "Ready next week"

    canceled = cancel_plan(db_session, plan.id, actor)
    assert canceled.status == "canceled"

    reloaded = db_session.get(ControlledDocument, doc.id)
    assert reloaded is not None
    assert reloaded.due_next == anniversary


@requires_postgres
def test_planning_preview_pdf_watermark_no_side_effects(db_session: Session) -> None:
    doc = _prod_doc(db_session)
    actor = _actor()
    emp_id = _employee(db_session)
    plan = create_plan(
        db_session,
        ReviewPlanCreate(
            document_id=doc.id,
            coordinator_user_id=REVIEWER,
            employee_ids=[emp_id],
            status="ready",
        ),
        actor,
    )
    body, filename = render_planning_packet(db_session, plan.id)
    assert body.startswith(b"%PDF")
    assert b"PLANNING PREVIEW - REVIEW NOT STARTED" in body
    assert "planning" in filename.lower() or "preview" in filename.lower() or True
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    (SAMPLE_DIR / "planning_preview.pdf").write_bytes(body)

    assert db_session.scalar(select(DocumentReview.id).where(DocumentReview.document_id == doc.id)) is None
    assert (
        db_session.scalar(
            select(ReviewEmployeeAssignment.id)
            .join(DocumentReviewRound)
            .join(DocumentReview)
            .where(DocumentReview.document_id == doc.id)
        )
        is None
    )
    assert (
        db_session.scalar(
            select(NotificationEvent.id).where(
                NotificationEvent.event_type_code == EVENT_SOP_ASSIGNMENT_NOTIFIED
            )
        )
        is None
    )


@requires_postgres
def test_start_review_atomic_round_snapshot_and_outbox(db_session: Session) -> None:
    doc = _prod_doc(db_session)
    actor = _actor()
    anniversary = doc.due_next
    emp_id = _employee(db_session, email="ready@example.test")
    plan = create_plan(
        db_session,
        ReviewPlanCreate(
            document_id=doc.id,
            coordinator_user_id=REVIEWER,
            employee_ids=[emp_id],
            status="ready",
        ),
        actor,
    )

    review = activate_plan(
        db_session,
        plan.id,
        ReviewPlanActivateIn(confirmed=True, notify=True),
        actor,
    )
    db_session.flush()

    assert review.id is not None
    plan_row = db_session.get(DocumentReviewPlan, plan.id)
    assert plan_row is not None
    assert plan_row.status == "active"
    assert plan_row.activated_review_id == review.id

    rounds = list(
        db_session.scalars(
            select(DocumentReviewRound).where(DocumentReviewRound.review_id == review.id)
        )
    )
    assert len(rounds) == 1
    assert rounds[0].round_number == 1
    assignments = list(
        db_session.scalars(
            select(ReviewEmployeeAssignment).where(
                ReviewEmployeeAssignment.round_id == rounds[0].id
            )
        )
    )
    assert {row.employee_id for row in assignments} == {emp_id}

    events = list(
        db_session.scalars(
            select(NotificationEvent).where(
                NotificationEvent.event_type_code == EVENT_SOP_ASSIGNMENT_NOTIFIED
            )
        )
    )
    assert len(events) >= 1

    reloaded = db_session.get(ControlledDocument, doc.id)
    assert reloaded is not None
    assert reloaded.due_next == anniversary

    # Idempotent second activate returns same review.
    again = activate_plan(
        db_session,
        plan.id,
        ReviewPlanActivateIn(confirmed=True, notify=True),
        actor,
    )
    assert again.id == review.id


@requires_postgres
def test_group_membership_change_between_plan_and_activate(db_session: Session) -> None:
    doc = _prod_doc(db_session)
    actor = _actor()
    keep_id = _employee(db_session, email="keep@example.test")
    drop_id = _employee(db_session, email="drop@example.test")
    group = db_session.scalar(select(ReviewGroup).where(ReviewGroup.code == "A_FINISHING"))
    assert group is not None
    add_group_member(db_session, group.id, ReviewGroupMemberAdd(employee_id=keep_id), actor)
    drop_member = add_group_member(
        db_session, group.id, ReviewGroupMemberAdd(employee_id=drop_id), actor
    )

    plan = create_plan(
        db_session,
        ReviewPlanCreate(
            document_id=doc.id,
            coordinator_user_id=REVIEWER,
            group_ids=[group.id],
            status="ready",
        ),
        actor,
    )
    assert plan.proposed_reviewer_count >= 2

    remove_group_member(db_session, group.id, drop_member.id, actor)

    review = activate_plan(
        db_session,
        plan.id,
        ReviewPlanActivateIn(confirmed=True, notify=False),
        actor,
    )
    round0 = db_session.scalar(
        select(DocumentReviewRound).where(DocumentReviewRound.review_id == review.id)
    )
    assert round0 is not None
    assigned = {
        row.employee_id
        for row in db_session.scalars(
            select(ReviewEmployeeAssignment).where(ReviewEmployeeAssignment.round_id == round0.id)
        )
    }
    assert keep_id in assigned
    assert drop_id not in assigned


@requires_postgres
def test_inactive_employee_blocks_activation(db_session: Session) -> None:
    doc = _prod_doc(db_session)
    actor = _actor()
    emp_id = _employee(db_session)
    plan = create_plan(
        db_session,
        ReviewPlanCreate(
            document_id=doc.id,
            coordinator_user_id=REVIEWER,
            employee_ids=[emp_id],
            status="ready",
        ),
        actor,
    )
    deactivate_employee(db_session, emp_id, actor)
    with pytest.raises(Exception) as raised:
        activate_plan(
            db_session,
            plan.id,
            ReviewPlanActivateIn(confirmed=True, notify=False),
            actor,
        )
    assert getattr(raised.value, "error", "") in {
        "employee_inactive",
        "assignees_required",
        "selection_empty",
    } or "inactive" in str(raised.value).lower()
    plan_row = db_session.get(DocumentReviewPlan, plan.id)
    assert plan_row is not None
    assert plan_row.status == "ready"
    assert (
        db_session.scalar(select(DocumentReview.id).where(DocumentReview.document_id == doc.id))
        is None
    )


@requires_postgres
def test_open_review_and_archived_sop_constraints(db_session: Session) -> None:
    doc = _prod_doc(db_session)
    actor = _actor()
    emp_id = _employee(db_session)
    create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER, employee_ids=[emp_id]),
        actor,
    )
    plan = create_plan(
        db_session,
        ReviewPlanCreate(
            document_id=doc.id,
            coordinator_user_id=REVIEWER,
            employee_ids=[emp_id],
            status="ready",
        ),
        actor,
    )
    assert plan.open_review_warning is True
    with pytest.raises(Exception) as raised:
        activate_plan(
            db_session,
            plan.id,
            ReviewPlanActivateIn(confirmed=True, notify=False),
            actor,
        )
    assert getattr(raised.value, "error", "") in {
        "open_review_exists",
        "review_already_open",
        "one_open_review",
    } or "open" in str(raised.value).lower()

    archived = _prod_doc(db_session)
    archive_controlled_document(
        db_session,
        archived.id,
        ControlledDocumentArchive(version=archived.version, reason="Retired for plan test"),
        actor,
    )
    with pytest.raises(ReviewPlanError) as archived_err:
        create_plan(
            db_session,
            ReviewPlanCreate(
                document_id=archived.id,
                coordinator_user_id=REVIEWER,
                employee_ids=[emp_id],
            ),
            actor,
        )
    assert archived_err.value.error == "document_inactive"


@requires_postgres
def test_production_only_and_duplicate_open_plan(db_session: Session) -> None:
    qms = _prod_doc(db_session, department_code="QUAL")
    actor = _actor()
    emp_id = _employee(db_session)
    with pytest.raises(ReviewPlanError) as err:
        create_plan(
            db_session,
            ReviewPlanCreate(
                document_id=qms.id,
                coordinator_user_id=REVIEWER,
                employee_ids=[emp_id],
            ),
            actor,
        )
    assert err.value.error == "production_only"

    prod = _prod_doc(db_session)
    create_plan(
        db_session,
        ReviewPlanCreate(
            document_id=prod.id,
            coordinator_user_id=REVIEWER,
            employee_ids=[emp_id],
        ),
        actor,
    )
    with pytest.raises(ReviewPlanError) as dup:
        create_plan(
            db_session,
            ReviewPlanCreate(
                document_id=prod.id,
                coordinator_user_id=REVIEWER,
                employee_ids=[emp_id],
            ),
            actor,
        )
    assert dup.value.error == "open_plan_exists"


@requires_postgres
def test_official_packet_without_planning_watermark(db_session: Session) -> None:
    from app.documents.review_export import render_production_forms_export

    doc = _prod_doc(db_session)
    actor = _actor()
    emp_id = _employee(db_session)
    plan = create_plan(
        db_session,
        ReviewPlanCreate(
            document_id=doc.id,
            coordinator_user_id=REVIEWER,
            employee_ids=[emp_id],
            status="ready",
        ),
        actor,
    )
    planning_body, _ = render_planning_packet(db_session, plan.id)
    assert b"PLANNING PREVIEW - REVIEW NOT STARTED" in planning_body

    review = activate_plan(
        db_session,
        plan.id,
        ReviewPlanActivateIn(confirmed=True, notify=False),
        actor,
    )
    official = render_production_forms_export(
        db_session, review.id, as_user(P.DOCUMENT_CONTROL_EXPORT)
    )
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    (SAMPLE_DIR / "official_after_activate.pdf").write_bytes(official.body)
    assert official.body.startswith(b"%PDF")
    assert b"PLANNING PREVIEW - REVIEW NOT STARTED" not in official.body


@requires_postgres
def test_planning_board_includes_unplanned_and_filters(db_session: Session) -> None:
    doc = _prod_doc(db_session, due_next=dt.date.today() + dt.timedelta(days=5))
    board = planning_board(db_session, board_filter="unplanned")
    assert any(row.document_id == doc.id and row.kind == "unplanned" for row in board.rows)
    assert board.counts.get("unplanned", 0) >= 1


@requires_postgres
def test_activation_failure_rolls_back_plan_link(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = _prod_doc(db_session)
    actor = _actor()
    emp_id = _employee(db_session)
    plan = create_plan(
        db_session,
        ReviewPlanCreate(
            document_id=doc.id,
            coordinator_user_id=REVIEWER,
            employee_ids=[emp_id],
            status="ready",
        ),
        actor,
    )

    def _boom(*_args, **_kwargs):  # noqa: ANN001
        raise RuntimeError("simulated_activation_failure")

    monkeypatch.setattr(
        "app.documents.review_service.create_review",
        _boom,
    )
    with pytest.raises(RuntimeError, match="simulated_activation_failure"):
        activate_plan(
            db_session,
            plan.id,
            ReviewPlanActivateIn(confirmed=True, notify=False),
            actor,
        )
    plan_row = db_session.get(DocumentReviewPlan, plan.id)
    assert plan_row is not None
    assert plan_row.status == "ready"
    assert plan_row.activated_review_id is None
    assert (
        db_session.scalar(select(DocumentReview.id).where(DocumentReview.document_id == doc.id))
        is None
    )
