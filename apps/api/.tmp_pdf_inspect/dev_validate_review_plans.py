"""One-shot DEV validation: plan → planning PDF → activate → official PDF."""

from __future__ import annotations

import datetime as dt
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from principals import as_user  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.auth.models import User  # noqa: E402
from app.core.permissions import Permission  # noqa: E402
from app.documents.models import (  # noqa: E402
    ControlledDocument,
    Department,
    DocumentReview,
    DocumentReviewPlan,
    ReviewEmployee,
)
from app.documents.reference import OPEN_REVIEW_STATUSES  # noqa: E402
from app.documents.review_export import render_production_forms_export  # noqa: E402
from app.documents.review_plan_service import (  # noqa: E402
    activate_plan,
    create_plan,
    render_planning_packet,
)
from app.documents.schemas import ReviewPlanActivateIn, ReviewPlanCreate  # noqa: E402
from app.documents.service import Actor  # noqa: E402

out_dir = Path(__file__).resolve().parent / "review_plan_samples"
out_dir.mkdir(parents=True, exist_ok=True)

engine = create_engine(os.environ["DATABASE_URL"])
assert engine.url.database == "operations_platform_dev", engine.url.database
SessionLocal = sessionmaker(bind=engine)

with SessionLocal() as db:
    prod = db.scalar(select(Department).where(Department.code == "PROD"))
    assert prod is not None
    open_plan_docs = set(
        db.scalars(
            select(DocumentReviewPlan.document_id).where(
                DocumentReviewPlan.status.in_(("draft", "ready", "active"))
            )
        )
    )
    open_review_docs = set(
        db.scalars(
            select(DocumentReview.document_id).where(
                DocumentReview.status.in_(tuple(OPEN_REVIEW_STATUSES))
            )
        )
    )
    blocked = open_plan_docs | open_review_docs
    stmt = (
        select(ControlledDocument)
        .where(
            ControlledDocument.department_id == prod.id,
            ControlledDocument.status == "active",
        )
        .order_by(ControlledDocument.document_number)
    )
    docs = list(db.scalars(stmt))
    doc = next((row for row in docs if row.id not in blocked), None)
    assert doc is not None, "No eligible Production SOP for planning"
    emp = db.scalar(
        select(ReviewEmployee)
        .where(ReviewEmployee.active.is_(True), ReviewEmployee.email.is_not(None))
        .limit(1)
    )
    assert emp is not None
    coordinator = db.scalar(select(User).where(User.email == "bobby.fitzgerald@lcygroup.com"))
    if coordinator is None:
        coordinator = db.scalar(select(User).where(User.status == "active").limit(1))
    assert coordinator is not None
    actor = Actor(actor_id=str(coordinator.id), now=dt.datetime.now(dt.UTC))
    anniversary = doc.due_next
    plan = create_plan(
        db,
        ReviewPlanCreate(
            document_id=doc.id,
            coordinator_user_id=str(coordinator.id),
            employee_ids=[emp.id],
            status="ready",
            planning_remarks="DEV validation plan",
        ),
        actor,
    )
    body, _filename = render_planning_packet(db, plan.id)
    (out_dir / "dev_planning_preview.pdf").write_bytes(body)
    assert b"PLANNING PREVIEW - REVIEW NOT STARTED" in body
    assert (
        db.scalar(
            select(DocumentReview.id).where(
                DocumentReview.document_id == doc.id,
                DocumentReview.status.in_(tuple(OPEN_REVIEW_STATUSES)),
            )
        )
        is None
    )
    review = activate_plan(
        db,
        plan.id,
        ReviewPlanActivateIn(confirmed=True, notify=True),
        actor,
    )
    db.commit()
    official = render_production_forms_export(
        db, review.id, as_user(Permission.DOCUMENT_CONTROL_EXPORT)
    )
    (out_dir / "dev_official_after_activate.pdf").write_bytes(official.body)
    assert b"PLANNING PREVIEW - REVIEW NOT STARTED" not in official.body
    reloaded = db.get(ControlledDocument, doc.id)
    assert reloaded is not None
    print("DOC", doc.document_number, "plan", plan.id, "review", review.id)
    print("PLANNING_BYTES", len(body), "OFFICIAL_BYTES", len(official.body))
    print("WATERMARK_PLANNING", True)
    print("WATERMARK_OFFICIAL", False)
    print("DUE_NEXT_UNCHANGED", reloaded.due_next == anniversary)
    print("SAMPLES", out_dir)
