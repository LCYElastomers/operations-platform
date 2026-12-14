"""Review rounds inside one document review cycle.

Covers multiple passes, frozen assignment snapshots, follow-up reuse,
final sign-off gates, and preservation of the original round.
"""

from __future__ import annotations

import datetime as dt
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from postgres_support import requires_postgres
from principals import as_user
from sqlalchemy import Connection, Engine, insert, select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.models import User, UserRole
from app.core.authorization import get_user_principal
from app.core.config import Settings, get_settings
from app.core.permissions import Permission
from app.documents.models import ControlledDocument, Department, ReviewGroup, ReviewGroupMember
from app.documents.register_service import create_controlled_document
from app.documents.review_schedule import calculate_next_review_schedule
from app.documents.review_service import create_review
from app.documents.roster_service import create_employee
from app.documents.schemas import (
    ControlledDocumentCreate,
    DocumentReviewCreate,
    ReviewEmployeeCreate,
)
from app.documents.service import Actor
from app.main import create_app

P = Permission
HEADERS = {"X-Requested-With": "operations-platform"}
VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
REVIEWER = "00000000-0000-4000-8000-000000000087"
SHAREPOINT = "https://contoso.sharepoint.com/sites/docs/rounds"


def test_review_round_migration_is_additive() -> None:
    source = next(VERSIONS.glob("*-0037_document_control_review_rounds.py")).read_text(
        encoding="utf-8"
    )
    assert 'revision: str = "0037"' in source
    assert 'down_revision: str | Sequence[str] | None = "0036"' in source
    assert "document_review_rounds" in source
    assert "round_id" in source
    assert "DROP TABLE" not in source.upper() or "downgrade" in source
    assert "review_employees" not in source.split("def upgrade")[1].split("def downgrade")[0]
    round_service = (
        Path(__file__).parents[1] / "app" / "documents" / "review_round_service.py"
    ).read_text(encoding="utf-8")
    assert "operatorhub" not in round_service.lower()
    assert "does not modify SharePoint" in round_service
    web = (
        Path(__file__).parents[2]
        / "web"
        / "src"
        / "features"
        / "documents"
        / "api.ts"
    ).read_text(encoding="utf-8")
    assert "contentWindow?.print()" in web


def test_quality_safety_isolation_unchanged() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/quality/cost/records").status_code == 401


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


def _ensure_user(db: Session, user_id: str, email: str) -> None:
    user_uuid = uuid.UUID(user_id)
    now = dt.datetime.now(dt.UTC)
    if db.get(User, user_uuid) is None:
        db.add(
            User(
                id=user_uuid,
                email=email.lower(),
                name="Round Reviewer",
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


def _employee(db: Session, actor: Actor, *, name: str, number: str, external: str):
    return create_employee(
        db,
        ReviewEmployeeCreate(
            full_name=name,
            employee_number=number,
            source_system="MANUAL",
            external_source_id=external,
            shift="A",
            functional_area="Finishing",
        ),
        actor,
    )


def _round(body: dict, number: int) -> dict:
    return next(row for row in body["reviewRounds"] if row["roundNumber"] == number)


def _ok(response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


@requires_postgres
def test_follow_up_preserves_history_and_blocks_signoff(
    db_session: Session, app: FastAPI
) -> None:
    actor = Actor("00000000-0000-4000-8000-000000000001", dt.datetime.now(dt.UTC))
    qual = db_session.scalar(select(Department).where(Department.code == "QUAL"))
    assert qual is not None
    _ensure_user(db_session, REVIEWER, "round-reviewer@example.com")
    group = db_session.scalar(select(ReviewGroup).where(ReviewGroup.code == "A_FINISHING"))
    assert group is not None
    token = uuid.uuid4().hex[:8]
    original = _employee(
        db_session,
        actor,
        name="Round Snapshot Pat",
        number=f"R-{token}",
        external=f"manual-round-{token}",
    )
    solo = _employee(
        db_session,
        actor,
        name="Solo Reviewer",
        number=f"S-{token}",
        external=f"manual-solo-{token}",
    )
    late = _employee(
        db_session,
        actor,
        name="Late Joiner",
        number=f"L-{token}",
        external=f"manual-late-{token}",
    )
    db_session.add(
        ReviewGroupMember(
            group_id=group.id,
            employee_id=original.id,
            active=True,
            joined_at=actor.now,
            left_at=None,
            created_at=actor.now,
            created_by=actor.actor_id,
            updated_at=actor.now,
            updated_by=actor.actor_id,
        )
    )
    doc = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"RND-{token}",
            title="Round Target SOP",
            department_id=qual.id,
            document_type="sop",
            revision="4",
            review_frequency_days=365,
            due_next=dt.date(2026, 6, 1),
            document_owner="Owner",
            sharepoint_url=SHAREPOINT,
        ),
        actor,
    )
    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        actor,
    )
    db_session.commit()
    original_due = doc.due_next

    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW,
        P.DOCUMENT_CONTROL_MANAGE_REVIEWS,
        P.DOCUMENT_CONTROL_REVIEW,
        P.DOCUMENT_CONTROL_EXPORT,
        user_id=uuid.UUID(REVIEWER),
    )
    with TestClient(app) as client:
        started = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/start",
                json={"version": review.version},
                headers=HEADERS,
            )
        )
        created = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/rounds",
                json={
                    "version": started["version"],
                    "assignmentDate": "2026-12-01",
                    "dueDate": "2026-12-15",
                    "groupIds": [group.id],
                    "employeeIds": [solo.id],
                },
                headers=HEADERS,
            )
        )
        first = _round(created, 1)
        assert first["kind"] == "initial"
        assert first["status"] == "open"
        assert first["assignmentDate"] == "2026-12-01"
        assert first["dueDate"] == "2026-12-15"
        assert first["required"] is True
        names = {row["fullName"] for row in first["employeeAssignments"]}
        assert "Round Snapshot Pat" in names
        assert "Solo Reviewer" in names
        assert all(row["status"] == "pending" for row in first["employeeAssignments"])
        solo_row = next(
            row for row in first["employeeAssignments"] if row["fullName"] == "Solo Reviewer"
        )
        assert solo_row["groupName"] is None
        version = created["version"]

        saved = _ok(
            client.patch(
                f"/api/v1/documents/reviews/{review.id}/feedback",
                json={"version": version, "generalFindings": "Original finding"},
                headers=HEADERS,
            )
        )
        version = saved["version"]
        detail = _ok(client.get(f"/api/v1/documents/reviews/{review.id}", headers=HEADERS))
        assert _round(detail, 1)["generalFindings"] == "Original finding"

        blocked = client.post(
            f"/api/v1/documents/reviews/{review.id}/prepare-signoff",
            json={"version": version},
            headers=HEADERS,
        )
        assert blocked.status_code == 422
        assert blocked.json()["detail"]["error"] == "pending_assignments_block_signoff"

        changed = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/actions",
                json={"version": version, "description": "Update the startup step"},
                headers=HEADERS,
            )
        )
        version = changed["version"]
        action_id = changed["actions"][0]["id"]
        early = client.post(
            f"/api/v1/documents/reviews/{review.id}/rounds/follow-up",
            json={
                "version": version,
                "assignmentDate": "2026-12-20",
                "dueDate": "2026-12-31",
                "reusePrevious": True,
            },
            headers=HEADERS,
        )
        assert early.status_code == 422
        assert early.json()["detail"]["error"] == "open_actions_block_follow_up"

        resolved = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/actions/{action_id}/resolve",
                json={"version": version, "resolutionNotes": "Wording updated outside SharePoint"},
                headers=HEADERS,
            )
        )
        version = resolved["version"]
        db_session.add(
            ReviewGroupMember(
                group_id=group.id,
                employee_id=late.id,
                active=True,
                joined_at=actor.now,
                left_at=None,
                created_at=actor.now,
                created_by=actor.actor_id,
                updated_at=actor.now,
                updated_by=actor.actor_id,
            )
        )
        db_session.commit()

        follow = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/rounds/follow-up",
                json={
                    "version": version,
                    "assignmentDate": "2026-12-20",
                    "dueDate": "2026-12-31",
                    "reusePrevious": True,
                },
                headers=HEADERS,
            )
        )
        preserved = _round(follow, 1)
        second = _round(follow, 2)
        assert preserved["status"] == "closed"
        assert preserved["generalFindings"] == "Original finding"
        assert {row["status"] for row in preserved["employeeAssignments"]} == {"pending"}
        assert "Late Joiner" not in {row["fullName"] for row in preserved["employeeAssignments"]}
        assert second["kind"] == "follow_up"
        assert second["status"] == "open"
        assert second["reusedFromRoundId"] == preserved["id"]
        assert second["assignmentDate"] == "2026-12-20"
        copied = {row["fullName"]: row for row in second["employeeAssignments"]}
        assert set(copied) == names
        assert "Late Joiner" not in copied
        assert all(row["status"] == "pending" for row in copied.values())
        assert follow["generalFindings"] is None
        version = follow["version"]

        noted = _ok(
            client.patch(
                f"/api/v1/documents/reviews/{review.id}/feedback",
                json={"version": version, "generalFindings": "Second finding"},
                headers=HEADERS,
            )
        )
        version = noted["version"]
        still_blocked = client.post(
            f"/api/v1/documents/reviews/{review.id}/prepare-signoff",
            json={"version": version},
            headers=HEADERS,
        )
        assert still_blocked.status_code == 422
        assert still_blocked.json()["detail"]["error"] == "pending_assignments_block_signoff"

        for row in second["employeeAssignments"]:
            status = "excused" if row["fullName"] == "Solo Reviewer" else "completed"
            payload = {"version": version, "status": status}
            if status == "excused":
                payload["excusedReason"] = "Off shift"
            updated = _ok(
                client.patch(
                    f"/api/v1/documents/reviews/{review.id}/employee-assignments/{row['id']}",
                    json=payload,
                    headers=HEADERS,
                )
            )
            version = updated["version"]

        another = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/actions",
                json={"version": version, "description": "Clarify the hold point"},
                headers=HEADERS,
            )
        )
        version = another["version"]
        open_change = next(row for row in another["actions"] if row["status"] == "open")
        changes_block = client.post(
            f"/api/v1/documents/reviews/{review.id}/prepare-signoff",
            json={"version": version},
            headers=HEADERS,
        )
        assert changes_block.status_code == 422
        assert changes_block.json()["detail"]["error"] == "open_actions_block_signoff"
        cleared = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/actions/{open_change['id']}/resolve",
                json={"version": version, "resolutionNotes": "Hold point clarified"},
                headers=HEADERS,
            )
        )
        version = cleared["version"]
        ready = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/prepare-signoff",
                json={"version": version},
                headers=HEADERS,
            )
        )
        signed = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/sign-off",
                json={
                    "version": ready["version"],
                    "revision": "4",
                    "revisionAcknowledged": True,
                },
                headers=HEADERS,
            )
        )
        assert signed["status"] == "completed"
        # Review-cycle employee window (set at create); anniversary lives on the document.
        assert signed["dueDate"] == review.due_date.isoformat()

        final = _ok(client.get(f"/api/v1/documents/reviews/{review.id}", headers=HEADERS))
        assert _round(final, 1)["generalFindings"] == "Original finding"
        assert {row["status"] for row in _round(final, 1)["employeeAssignments"]} == {"pending"}
        assert _round(final, 2)["generalFindings"] == "Second finding"
        assert "Late Joiner" not in {
            row["fullName"] for row in _round(final, 2)["employeeAssignments"]
        }

        packet = client.get(
            f"/api/v1/documents/reviews/{review.id}/pdf",
            params={"type": "packet", "roundId": _round(final, 1)["id"]},
            headers=HEADERS,
        )
        assert packet.status_code == 200
        assert packet.headers["content-type"].startswith("application/pdf")
        assert "attachment;" in packet.headers["content-disposition"]
        assert b"Employee Review Round 1" in packet.content
        assert b"Round Snapshot Pat" in packet.content
        assert b"Original finding" in packet.content
        assert b"Late Joiner" not in packet.content
        assert b"Second finding" not in packet.content

    db_session.expire_all()
    document = db_session.get(ControlledDocument, doc.id)
    assert document is not None
    assert document.sharepoint_url == SHAREPOINT
    signed_at = dt.datetime.fromisoformat(signed["signedOffAt"])
    expected = calculate_next_review_schedule(
        previous_due_next=original_due,
        review_frequency_days=review.frequency_days_snapshot,
        completed_at=signed_at,
        review_frequency_unit=review.frequency_unit_snapshot,
    )
    assert document.due_next == expected.next_due_date
    assert document.due_next != original_due
    app.dependency_overrides.clear()


@requires_postgres
def test_follow_up_can_select_new_reviewers(db_session: Session, app: FastAPI) -> None:
    actor = Actor("00000000-0000-4000-8000-000000000001", dt.datetime.now(dt.UTC))
    qual = db_session.scalar(select(Department).where(Department.code == "QUAL"))
    assert qual is not None
    _ensure_user(db_session, REVIEWER, "round-reviewer-new@example.com")
    token = uuid.uuid4().hex[:8]
    first_person = _employee(
        db_session,
        actor,
        name="First Pass",
        number=f"F-{token}",
        external=f"manual-first-{token}",
    )
    replacement = _employee(
        db_session,
        actor,
        name="Replacement Reviewer",
        number=f"N-{token}",
        external=f"manual-new-{token}",
    )
    doc = create_controlled_document(
        db_session,
        ControlledDocumentCreate(
            document_number=f"NEW-{token}",
            title="New Reviewer SOP",
            department_id=qual.id,
            document_type="sop",
            revision="1",
            review_frequency_days=365,
            due_next=dt.date(2026, 8, 1),
            document_owner="Owner",
            sharepoint_url=SHAREPOINT,
        ),
        actor,
    )
    review = create_review(
        db_session,
        doc.id,
        DocumentReviewCreate(assigned_reviewer_user_id=REVIEWER),
        actor,
    )
    db_session.commit()

    app.dependency_overrides[get_user_principal] = lambda: as_user(
        P.DOCUMENT_CONTROL_VIEW,
        P.DOCUMENT_CONTROL_MANAGE_REVIEWS,
        P.DOCUMENT_CONTROL_REVIEW,
        user_id=uuid.UUID(REVIEWER),
    )
    with TestClient(app) as client:
        started = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/start",
                json={"version": review.version},
                headers=HEADERS,
            )
        )
        created = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/rounds",
                json={
                    "version": started["version"],
                    "assignmentDate": "2026-12-01",
                    "dueDate": "2026-12-10",
                    "groupIds": [],
                    "employeeIds": [first_person.id],
                },
                headers=HEADERS,
            )
        )
        changed = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/actions",
                json={"version": created["version"], "description": "Revise the checklist"},
                headers=HEADERS,
            )
        )
        action_id = changed["actions"][0]["id"]
        resolved = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/actions/{action_id}/resolve",
                json={"version": changed["version"], "resolutionNotes": "Checklist revised"},
                headers=HEADERS,
            )
        )
        follow = _ok(
            client.post(
                f"/api/v1/documents/reviews/{review.id}/rounds/follow-up",
                json={
                    "version": resolved["version"],
                    "assignmentDate": "2026-12-11",
                    "dueDate": "2026-12-18",
                    "reusePrevious": False,
                    "groupIds": [],
                    "employeeIds": [replacement.id],
                },
                headers=HEADERS,
            )
        )
        assert [row["fullName"] for row in _round(follow, 1)["employeeAssignments"]] == [
            "First Pass"
        ]
        assert _round(follow, 1)["status"] == "closed"
        assert [row["fullName"] for row in _round(follow, 2)["employeeAssignments"]] == [
            "Replacement Reviewer"
        ]
        assert _round(follow, 2)["employeeAssignments"][0]["status"] == "pending"
        assert _round(follow, 2)["reusedFromRoundId"] is None
    app.dependency_overrides.clear()
