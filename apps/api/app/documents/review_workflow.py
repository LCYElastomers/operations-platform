"""Pure controlled-document review state machine (DOCCTRL-040).

Mirrors OperatorHub SOP review transitions without importing Prisma or Next.js
code. Callers persist results inside a database transaction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.documents.reference import (
    ReviewActionStatus,
    ReviewOutcome,
    ReviewStatus,
)

ReviewCommandType = Literal[
    "start",
    "identify_change",
    "resolve_change",
    "prepare_signoff",
    "sign_off",
    "approve",
    "reassign",
]


class ReviewWorkflowError(ValueError):
    def __init__(self, error: str, message: str) -> None:
        super().__init__(message)
        self.error = error
        self.message = message


@dataclass(frozen=True)
class ReviewState:
    status: ReviewStatus
    assigned_reviewer_user_id: str | None
    signed_off_by: str | None
    requires_secondary_approval: bool
    revision_at_sign_off: str | None
    revision_verified: bool
    open_action_count: int
    action_count: int
    pending_assignment_count: int = 0


@dataclass(frozen=True)
class ReviewCommand:
    type: ReviewCommandType
    actor_id: str | None = None
    revision: str | None = None
    revision_acknowledged: bool = False
    action_status: ReviewActionStatus | None = None
    next_reviewer_user_id: str | None = None


@dataclass(frozen=True)
class ReviewTransition:
    status: ReviewStatus
    revision_at_sign_off: str | None
    revision_verified: bool
    outcome: ReviewOutcome | None
    completed: bool
    started: bool


def outcome_for_action_count(action_count: int) -> ReviewOutcome:
    return "changes_completed" if action_count > 0 else "no_change"


def assert_single_open_review(open_review_count: int) -> None:
    if open_review_count > 0:
        raise ReviewWorkflowError(
            "open_review_exists",
            "This document already has an open review cycle.",
        )


def _invalid(status: ReviewStatus, action: str) -> None:
    raise ReviewWorkflowError(
        "invalid_transition",
        f"Invalid review transition: {status} cannot {action}.",
    )


def _assert_signoff_clear(state: ReviewState) -> None:
    """Final sign-off waits for resolved changes and the current review round."""
    if state.open_action_count > 0:
        raise ReviewWorkflowError(
            "open_actions_block_signoff",
            "Unresolved required changes must be resolved before sign-off.",
        )
    if state.pending_assignment_count > 0:
        raise ReviewWorkflowError(
            "pending_assignments_block_signoff",
            "The current review round still has pending employees. "
            "Complete or excuse each assignment before sign-off.",
        )


def _assert_not_completed(state: ReviewState) -> None:
    if state.status == "completed":
        raise ReviewWorkflowError(
            "review_completed",
            "Completed reviews cannot be modified.",
        )


def apply_review_command(state: ReviewState, command: ReviewCommand) -> ReviewTransition:
    """Apply a review command. Does not touch the database."""
    _assert_not_completed(state)
    preserved = ReviewTransition(
        status=state.status,
        revision_at_sign_off=state.revision_at_sign_off,
        revision_verified=state.revision_verified,
        outcome=None,
        completed=False,
        started=False,
    )

    if command.type == "start":
        if state.status != "scheduled":
            _invalid(state.status, "start")
        return ReviewTransition(
            status="in_review",
            revision_at_sign_off=state.revision_at_sign_off,
            revision_verified=state.revision_verified,
            outcome=None,
            completed=False,
            started=True,
        )

    if command.type == "identify_change":
        if state.status == "scheduled":
            raise ReviewWorkflowError(
                "review_not_started",
                "Start the review before recording required changes.",
            )
        if state.status not in {"in_review", "changes_required", "ready_for_signoff"}:
            _invalid(state.status, "record a required change")
        return ReviewTransition(
            status="changes_required",
            revision_at_sign_off=state.revision_at_sign_off,
            revision_verified=state.revision_verified,
            outcome=None,
            completed=False,
            started=False,
        )

    if command.type == "resolve_change":
        if state.status != "changes_required":
            _invalid(state.status, "resolve a required change")
        if command.action_status != "open":
            raise ReviewWorkflowError(
                "action_already_resolved",
                "This required change is already resolved.",
            )
        if state.open_action_count < 1:
            raise ReviewWorkflowError(
                "no_open_actions",
                "This review has no open required changes.",
            )
        remaining = state.open_action_count - 1
        return ReviewTransition(
            status="changes_required" if remaining > 0 else "in_review",
            revision_at_sign_off=state.revision_at_sign_off,
            revision_verified=state.revision_verified,
            outcome=None,
            completed=False,
            started=False,
        )

    if command.type == "prepare_signoff":
        _assert_signoff_clear(state)
        if state.status not in {"in_review", "changes_required"}:
            _invalid(state.status, "prepare for sign-off")
        return ReviewTransition(
            status="ready_for_signoff",
            revision_at_sign_off=state.revision_at_sign_off,
            revision_verified=state.revision_verified,
            outcome=None,
            completed=False,
            started=False,
        )

    if command.type == "reassign":
        next_id = (command.next_reviewer_user_id or "").strip()
        if not next_id:
            raise ReviewWorkflowError("reviewer_required", "A reviewer is required.")
        if next_id == state.assigned_reviewer_user_id:
            raise ReviewWorkflowError(
                "reviewer_unchanged",
                "This reviewer is already assigned to the review.",
            )
        return preserved

    if command.type == "sign_off":
        if state.status != "ready_for_signoff":
            _invalid(state.status, "sign off")
        if (
            not state.assigned_reviewer_user_id
            or command.actor_id != state.assigned_reviewer_user_id
        ):
            raise ReviewWorkflowError(
                "not_assigned_reviewer",
                "Only the assigned reviewer can sign off this review.",
            )
        _assert_signoff_clear(state)
        if not command.revision_acknowledged:
            raise ReviewWorkflowError(
                "revision_ack_required",
                "Revision verification acknowledgment is required.",
            )
        revision = (command.revision or "").strip()
        if not revision:
            raise ReviewWorkflowError(
                "revision_required",
                "A revision number is required at sign-off.",
            )
        if state.revision_at_sign_off and state.revision_at_sign_off != revision:
            raise ReviewWorkflowError(
                "revision_immutable",
                "Historical revision numbers cannot be overwritten.",
            )
        completing = not state.requires_secondary_approval
        return ReviewTransition(
            status="completed" if completing else "pending_approval",
            revision_at_sign_off=state.revision_at_sign_off or revision,
            revision_verified=True,
            outcome=outcome_for_action_count(state.action_count) if completing else None,
            completed=completing,
            started=False,
        )

    if command.type == "approve":
        if not state.requires_secondary_approval:
            raise ReviewWorkflowError(
                "secondary_not_required",
                "Secondary approval is not required for this review.",
            )
        if state.status != "pending_approval":
            _invalid(state.status, "record secondary approval")
        _assert_signoff_clear(state)
        if not state.revision_at_sign_off or not state.revision_verified:
            raise ReviewWorkflowError(
                "revision_ack_required",
                "Revision verification acknowledgment is required.",
            )
        if not state.signed_off_by:
            raise ReviewWorkflowError(
                "signoff_required",
                "Secondary approval requires a recorded reviewer sign-off.",
            )
        if command.actor_id == state.signed_off_by:
            raise ReviewWorkflowError(
                "approver_same_as_reviewer",
                "Secondary approval must be performed by a different user "
                "from the reviewer who signed off.",
            )
        return ReviewTransition(
            status="completed",
            revision_at_sign_off=state.revision_at_sign_off,
            revision_verified=True,
            outcome=outcome_for_action_count(state.action_count),
            completed=True,
            started=False,
        )

    raise ReviewWorkflowError(
        "unsupported_command",
        f"Unsupported review command: {command.type}",
    )

