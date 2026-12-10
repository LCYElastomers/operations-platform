"""Document Control review-due reminders (DOCCTRL-080).

Publishes into the shared notification outbox. Never calls Resend.

    python -m app.documents.reminders run [--dry-run] [--today YYYY-MM-DD]

Host cron (document only; do not install in this ticket)::

    cd /path/to/operations-platform && docker compose exec -T api \\
      python -m app.documents.reminders run
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import re
import sys
import uuid
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from sqlalchemy import Select, func, select, text
from sqlalchemy.orm import Session, joinedload

from app.auth.models import User
from app.core.config import get_settings
from app.documents.models import ControlledDocument, DocumentReview
from app.documents.reference import DOCUMENT_TYPES, OPEN_REVIEW_STATUSES, REVIEW_STATUSES
from app.notifications.models import NotificationEvent, NotificationWorkflow, WorkflowRecipientRule
from app.notifications.publisher import has_enabled_workflow, publish_notification_event
from app.notifications.recipients import resolve_recipients
from app.safety.site_calendar import site_today

logger = logging.getLogger(__name__)

ENTITY_DOCUMENT = "documents.controlled_document"

EVENT_DUE_IN_60 = "document_control.review.due_in_60_days"
EVENT_DUE_IN_30 = "document_control.review.due_in_30_days"
EVENT_DUE_IN_7 = "document_control.review.due_in_7_days"
EVENT_OVERDUE = "document_control.review.overdue"

WORKFLOW_OVERDUE = "document_control.review.overdue.recipients"

DEFAULT_OVERDUE_INTERVAL_DAYS = 7
MIN_OVERDUE_INTERVAL_DAYS = 1
MAX_OVERDUE_INTERVAL_DAYS = 90

FIXED_MILESTONES: tuple[tuple[int, str], ...] = (
    (60, EVENT_DUE_IN_60),
    (30, EVENT_DUE_IN_30),
    (7, EVENT_DUE_IN_7),
)

EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$", re.I)

MilestoneKind = Literal["due_in_60", "due_in_30", "due_in_7", "overdue"]


@dataclass(frozen=True)
class ReminderCandidate:
    document_id: int
    document_number: str
    title: str
    department: str
    due_next: dt.date
    event_type_code: str
    milestone: MilestoneKind
    days_until: int
    idempotency_key: str
    payload: dict[str, Any]
    recipient_summary: str
    open_review_id: int | None


@dataclass
class ReminderRunResult:
    today: dt.date
    overdue_interval_days: int
    dry_run: bool
    queued: list[ReminderCandidate] = field(default_factory=list)
    skipped_duplicate: list[ReminderCandidate] = field(default_factory=list)
    skipped_disabled: list[ReminderCandidate] = field(default_factory=list)
    unresolved_recipients: list[ReminderCandidate] = field(default_factory=list)
    skipped_other: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "today": self.today.isoformat(),
            "overdue_interval_days": self.overdue_interval_days,
            "dry_run": self.dry_run,
            "queued": len(self.queued),
            "skipped_duplicate": len(self.skipped_duplicate),
            "skipped_disabled": len(self.skipped_disabled),
            "unresolved_recipients": len(self.unresolved_recipients),
            "skipped_other": len(self.skipped_other),
        }


def overdue_interval_days(session: Session) -> int:
    """Read configurable interval from the overdue workflow schedule_config_json."""
    workflow = session.scalar(
        select(NotificationWorkflow).where(NotificationWorkflow.code == WORKFLOW_OVERDUE)
    )
    if workflow is None or not workflow.schedule_config_json:
        return DEFAULT_OVERDUE_INTERVAL_DAYS
    raw = workflow.schedule_config_json.get("overdue_interval_days")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_OVERDUE_INTERVAL_DAYS
    return max(MIN_OVERDUE_INTERVAL_DAYS, min(MAX_OVERDUE_INTERVAL_DAYS, value))


def _base_url() -> str:
    settings = get_settings()
    return (settings.app_public_url or "").rstrip("/")


def _open_reviews_by_document(session: Session) -> dict[int, DocumentReview]:
    rows = session.scalars(
        select(DocumentReview).where(DocumentReview.status.in_(tuple(OPEN_REVIEW_STATUSES)))
    ).all()
    return {row.document_id: row for row in rows}


def _eligible_documents_statement() -> Select[tuple[ControlledDocument]]:
    return (
        select(ControlledDocument)
        .options(joinedload(ControlledDocument.department))
        .where(
            ControlledDocument.status == "active",
            ControlledDocument.archived_at.is_(None),
            ControlledDocument.due_next.is_not(None),
        )
        .order_by(ControlledDocument.id)
    )


def _resolve_owner_user(session: Session, owner_text: str) -> User | None:
    """Match free-text owner to an active platform user (email or exact name)."""
    value = (owner_text or "").strip()
    if not value:
        return None
    if EMAIL_RE.match(value):
        user = session.scalar(
            select(User).where(func.lower(User.email) == value.lower(), User.status == "active")
        )
        if user is not None:
            return user
    return session.scalar(
        select(User).where(func.lower(User.name) == value.lower(), User.status == "active")
    )


def _build_payload(
    session: Session,
    *,
    document: ControlledDocument,
    open_review: DocumentReview | None,
    due_next: dt.date,
    days_until: int,
    milestone: MilestoneKind,
) -> tuple[dict[str, Any], str | None]:
    """Return payload and a human recipient summary, or None summary when unresolved."""
    base = _base_url()
    department_name = document.department.name if document.department is not None else ""
    type_label = DOCUMENT_TYPES.get(document.document_type, document.document_type)
    if open_review is not None:
        review_path = f"/documents/reviews/{open_review.id}"
        review_url = f"{base}{review_path}" if base else review_path
        status_label = REVIEW_STATUSES.get(open_review.status, open_review.status)
        try:
            reviewer = session.get(User, uuid.UUID(str(open_review.assigned_reviewer_user_id)))
        except ValueError:
            reviewer = None
        if reviewer is None or reviewer.status != "active":
            return {}, None
        payload = {
            "assigned_user_id": str(reviewer.id),
            "assigned_name": reviewer.name,
            "owner_name": document.document_owner,
            "owner_user_id": None,
            "owner_email": None,
            "document.number": document.document_number,
            "document.title": document.title,
            "document.department": department_name,
            "document.type": type_label,
            "document.owner": document.document_owner,
            "review.due_date": due_next.isoformat(),
            "review.status": status_label,
            "review.url": review_url,
            "assigned_reviewer.name": reviewer.name,
            "reminder.days_until": days_until,
            "reminder.milestone": milestone,
            "entity.reference": document.document_number,
            "entity.url": review_url,
        }
        return payload, f"assigned_reviewer:{reviewer.email}"

    owner = _resolve_owner_user(session, document.document_owner)
    register_url = f"{base}/documents/register" if base else "/documents/register"
    if owner is not None:
        payload = {
            "assigned_user_id": str(owner.id),
            "assigned_name": owner.name,
            "owner_name": owner.name,
            "owner_user_id": str(owner.id),
            "owner_email": owner.email,
            "document.number": document.document_number,
            "document.title": document.title,
            "document.department": department_name,
            "document.type": type_label,
            "document.owner": document.document_owner,
            "review.due_date": due_next.isoformat(),
            "review.status": "Scheduled",
            "review.url": register_url,
            "assigned_reviewer.name": owner.name,
            "reminder.days_until": days_until,
            "reminder.milestone": milestone,
            "entity.reference": document.document_number,
            "entity.url": register_url,
        }
        return payload, f"document_owner:{owner.email}"

    # Department distribution addresses come only from workflow recipient-rule
    # config (trusted admin configuration), never from free-text document fields.
    return {
        "assigned_user_id": None,
        "assigned_name": "",
        "owner_name": document.document_owner,
        "owner_user_id": None,
        "owner_email": None,
        "document.number": document.document_number,
        "document.title": document.title,
        "document.department": department_name,
        "document.type": type_label,
        "document.owner": document.document_owner,
        "review.due_date": due_next.isoformat(),
        "review.status": "Scheduled",
        "review.url": register_url,
        "assigned_reviewer.name": "",
        "reminder.days_until": days_until,
        "reminder.milestone": milestone,
        "entity.reference": document.document_number,
        "entity.url": register_url,
    }, None


def _workflow_rules(session: Session, event_type_code: str) -> list[WorkflowRecipientRule]:
    workflow = session.scalar(
        select(NotificationWorkflow)
        .where(
            NotificationWorkflow.event_type_code == event_type_code,
            NotificationWorkflow.enabled.is_(True),
        )
        .limit(1)
    )
    if workflow is None:
        return []
    return list(
        session.scalars(
            select(WorkflowRecipientRule)
            .where(WorkflowRecipientRule.workflow_id == workflow.id)
            .order_by(WorkflowRecipientRule.display_order)
        )
    )


def _recipient_resolvable(
    session: Session, event_type_code: str, payload: dict[str, Any]
) -> tuple[bool, str]:
    """Return whether workflow rules resolve at least one TO/CC/BCC address."""
    rules = _workflow_rules(session, event_type_code)
    if not rules:
        # Workflow may be disabled or missing; caller handles disabled separately.
        # If enabled but rules empty, treat as unresolved.
        return False, "no_recipient_rules"
    # Inject department emails from rule config into payload for department strategy.
    enriched = dict(payload)
    for rule in rules:
        if rule.strategy_code == "department" and rule.active:
            emails = (rule.strategy_config_json or {}).get("emails") or []
            if emails:
                enriched["department_emails"] = emails
    to_list, cc_list, bcc_list = resolve_recipients(session, rules, payload=enriched)
    total = len(to_list) + len(cc_list) + len(bcc_list)
    if total == 0:
        return False, "no_matching_recipients"
    summary = ", ".join(r.email for r in [*to_list, *cc_list, *bcc_list])
    return True, summary


def _idempotency_exists(session: Session, key: str) -> bool:
    return (
        session.scalar(
            select(NotificationEvent.id).where(NotificationEvent.idempotency_key == key)
        )
        is not None
    )


def _fixed_key(event_code: str, document_id: int, due_next: dt.date, days: int) -> str:
    return f"{event_code}:{document_id}:{due_next.isoformat()}:m{days}"


def _overdue_key(
    document_id: int, due_next: dt.date, period: int
) -> str:
    return f"{EVENT_OVERDUE}:{document_id}:{due_next.isoformat()}:overdue:p{period}"


def _overdue_period(days_overdue: int, interval_days: int) -> int:
    """Bucket index for recurring overdue reminders (0 on first overdue day)."""
    if days_overdue < 1:
        raise ValueError("days_overdue must be >= 1")
    return (days_overdue - 1) // interval_days


def plan_reminders(
    session: Session,
    *,
    today: dt.date,
    overdue_interval: int | None = None,
) -> list[ReminderCandidate]:
    """Compute reminder candidates for active scheduled documents (no writes)."""
    interval = overdue_interval if overdue_interval is not None else overdue_interval_days(session)
    interval = max(MIN_OVERDUE_INTERVAL_DAYS, min(MAX_OVERDUE_INTERVAL_DAYS, interval))
    open_by_doc = _open_reviews_by_document(session)
    candidates: list[ReminderCandidate] = []

    documents = session.scalars(_eligible_documents_statement()).unique().all()
    for document in documents:
        due_next = document.due_next
        if due_next is None:
            continue
        days_until = (due_next - today).days
        open_review = open_by_doc.get(document.id)

        targets: list[tuple[str, MilestoneKind, int, str]] = []
        for days, event_code in FIXED_MILESTONES:
            if days_until == days:
                kind: MilestoneKind = (
                    "due_in_60" if days == 60 else "due_in_30" if days == 30 else "due_in_7"
                )
                targets.append(
                    (
                        event_code,
                        kind,
                        days_until,
                        _fixed_key(event_code, document.id, due_next, days),
                    )
                )
        if days_until < 0:
            days_overdue = -days_until
            period = _overdue_period(days_overdue, interval)
            targets.append(
                (
                    EVENT_OVERDUE,
                    "overdue",
                    days_until,
                    _overdue_key(document.id, due_next, period),
                )
            )

        for event_code, milestone, days, key in targets:
            payload, recipient_hint = _build_payload(
                session,
                document=document,
                open_review=open_review,
                due_next=due_next,
                days_until=days,
                milestone=milestone,
            )
            candidates.append(
                ReminderCandidate(
                    document_id=document.id,
                    document_number=document.document_number,
                    title=document.title,
                    department=(
                        document.department.name if document.department is not None else ""
                    ),
                    due_next=due_next,
                    event_type_code=event_code,
                    milestone=milestone,
                    days_until=days,
                    idempotency_key=key,
                    payload=payload,
                    recipient_summary=recipient_hint or "",
                    open_review_id=open_review.id if open_review is not None else None,
                )
            )
    return candidates


def run_reminders(
    session: Session,
    *,
    today: dt.date | None = None,
    dry_run: bool = False,
    overdue_interval: int | None = None,
) -> ReminderRunResult:
    """Evaluate and optionally publish Document Control review reminders."""
    as_of = today or site_today(dt.datetime.now(dt.UTC))
    interval = overdue_interval if overdue_interval is not None else overdue_interval_days(session)
    result = ReminderRunResult(today=as_of, overdue_interval_days=interval, dry_run=dry_run)

    # Serialize concurrent scheduler processes for this transaction.
    if not dry_run:
        session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 0xD0CC_7080})

    candidates = plan_reminders(session, today=as_of, overdue_interval=interval)
    for candidate in candidates:
        if not has_enabled_workflow(session, candidate.event_type_code):
            result.skipped_disabled.append(candidate)
            continue
        if _idempotency_exists(session, candidate.idempotency_key):
            result.skipped_duplicate.append(candidate)
            continue

        ok, summary = _recipient_resolvable(
            session, candidate.event_type_code, candidate.payload
        )
        if not ok:
            result.unresolved_recipients.append(
                replace(
                    candidate,
                    recipient_summary=candidate.recipient_summary or summary,
                )
            )
            continue

        labeled = replace(candidate, recipient_summary=summary)
        if dry_run:
            result.queued.append(labeled)
            continue

        publish_notification_event(
            session,
            event_type_code=candidate.event_type_code,
            entity_type=ENTITY_DOCUMENT,
            entity_id=str(candidate.document_id),
            entity_reference=candidate.document_number,
            payload=candidate.payload,
            actor_user_id=None,
            idempotency_key=candidate.idempotency_key,
            occurred_at=dt.datetime.now(dt.UTC),
        )
        # Unique idempotency_key makes concurrent losers a no-op insert; both
        # callers observe a single event row. Count as queued once per run key.
        result.queued.append(labeled)
    return result


def _print_result(result: ReminderRunResult) -> None:
    mode = "DRY-RUN" if result.dry_run else "RUN"
    print(
        f"[{mode}] today={result.today.isoformat()} "
        f"overdue_interval_days={result.overdue_interval_days}"
    )
    print(
        f"queued={len(result.queued)} "
        f"skipped_duplicate={len(result.skipped_duplicate)} "
        f"skipped_disabled={len(result.skipped_disabled)} "
        f"unresolved_recipients={len(result.unresolved_recipients)}"
    )
    for label, rows in (
        ("QUEUED", result.queued),
        ("DUPLICATE", result.skipped_duplicate),
        ("DISABLED", result.skipped_disabled),
        ("UNRESOLVED", result.unresolved_recipients),
    ):
        for row in rows:
            print(
                f"  {label}: {row.document_number} {row.event_type_code} "
                f"due={row.due_next.isoformat()} days_until={row.days_until} "
                f"recipient={row.recipient_summary or '-'} "
                f"key={row.idempotency_key}"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.documents.reminders")
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd = sub.add_parser("run", help="evaluate and publish review-due reminders")
    run_cmd.add_argument(
        "--dry-run",
        action="store_true",
        help="report eligible reminders without writing or sending",
    )
    run_cmd.add_argument(
        "--today",
        type=dt.date.fromisoformat,
        default=None,
        help="override America/Chicago today (YYYY-MM-DD) for tests",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=get_settings().log_level)

    settings = get_settings()
    if settings.database_url is None:
        print("DATABASE_URL is not set.", file=sys.stderr)
        return 2
    # Settings already refuse production-shaped DB names outside production;
    # print only the environment (never unwrap secret URL values here).
    print(f"environment={settings.environment}")

    from app.db.session import get_sessionmaker

    sessionmaker = get_sessionmaker()
    with sessionmaker() as session:
        try:
            result = run_reminders(session, today=args.today, dry_run=args.dry_run)
            if args.dry_run:
                session.rollback()
            else:
                session.commit()
        except Exception:
            session.rollback()
            logger.exception("Document Control reminders failed")
            raise
    _print_result(result)
    if settings.email_live_ready:
        print("Warning: email_live_ready is true; ensure workflows stay disabled in DEV.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
