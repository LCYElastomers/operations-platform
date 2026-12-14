"""DOCCTRL-040: pure review workflow and schedule helpers (no database)."""

import datetime as dt

import pytest

from app.documents.review_schedule import calculate_next_review_schedule
from app.documents.review_workflow import (
    ReviewCommand,
    ReviewState,
    ReviewWorkflowError,
    apply_review_command,
    assert_single_open_review,
    outcome_for_action_count,
)


def _state(**overrides: object) -> ReviewState:
    base = ReviewState(
        status="scheduled",
        assigned_reviewer_user_id="reviewer-1",
        signed_off_by=None,
        requires_secondary_approval=False,
        revision_at_sign_off=None,
        revision_verified=False,
        open_action_count=0,
        action_count=0,
    )
    return ReviewState(**{**base.__dict__, **overrides})  # type: ignore[arg-type]


def test_outcome_and_single_open() -> None:
    assert outcome_for_action_count(0) == "no_change"
    assert outcome_for_action_count(2) == "changes_completed"
    assert_single_open_review(0)
    with pytest.raises(ReviewWorkflowError) as err:
        assert_single_open_review(1)
    assert err.value.error == "open_review_exists"


def test_happy_path_no_changes_completes() -> None:
    state = _state()
    started = apply_review_command(state, ReviewCommand(type="start"))
    assert started.status == "in_review" and started.started
    prepared = apply_review_command(
        _state(status="in_review"), ReviewCommand(type="prepare_signoff")
    )
    assert prepared.status == "ready_for_signoff"
    done = apply_review_command(
        _state(status="ready_for_signoff"),
        ReviewCommand(
            type="sign_off",
            actor_id="reviewer-1",
            revision="3",
            revision_acknowledged=True,
        ),
    )
    assert done.completed and done.status == "completed"
    assert done.outcome == "no_change"
    assert done.revision_verified


def test_pending_round_blocks_final_signoff() -> None:
    with pytest.raises(ReviewWorkflowError) as blocked:
        apply_review_command(
            _state(status="in_review", pending_assignment_count=2),
            ReviewCommand(type="prepare_signoff"),
        )
    assert blocked.value.error == "pending_assignments_block_signoff"
    with pytest.raises(ReviewWorkflowError) as still_open:
        apply_review_command(
            _state(status="in_review", open_action_count=1, pending_assignment_count=0),
            ReviewCommand(type="prepare_signoff"),
        )
    assert still_open.value.error == "open_actions_block_signoff"
    with pytest.raises(ReviewWorkflowError) as signed:
        apply_review_command(
            _state(status="ready_for_signoff", pending_assignment_count=1),
            ReviewCommand(
                type="sign_off",
                actor_id="reviewer-1",
                revision="3",
                revision_acknowledged=True,
            ),
        )
    assert signed.value.error == "pending_assignments_block_signoff"
    prepared = apply_review_command(
        _state(status="in_review", pending_assignment_count=0),
        ReviewCommand(type="prepare_signoff"),
    )
    assert prepared.status == "ready_for_signoff"


def test_changes_block_signoff_until_resolved() -> None:
    with pytest.raises(ReviewWorkflowError) as blocked:
        apply_review_command(
            _state(status="in_review", open_action_count=1),
            ReviewCommand(type="prepare_signoff"),
        )
    assert blocked.value.error == "open_actions_block_signoff"
    resolved = apply_review_command(
        _state(status="changes_required", open_action_count=1, action_count=1),
        ReviewCommand(type="resolve_change", action_status="open"),
    )
    assert resolved.status == "in_review"


def test_secondary_approval_requires_different_user() -> None:
    pending = apply_review_command(
        _state(status="ready_for_signoff", requires_secondary_approval=True),
        ReviewCommand(
            type="sign_off",
            actor_id="reviewer-1",
            revision="1",
            revision_acknowledged=True,
        ),
    )
    assert pending.status == "pending_approval" and not pending.completed
    with pytest.raises(ReviewWorkflowError) as same:
        apply_review_command(
            _state(
                status="pending_approval",
                requires_secondary_approval=True,
                signed_off_by="reviewer-1",
                revision_at_sign_off="1",
                revision_verified=True,
                action_count=1,
            ),
            ReviewCommand(type="approve", actor_id="reviewer-1"),
        )
    assert same.value.error == "approver_same_as_reviewer"
    approved = apply_review_command(
        _state(
            status="pending_approval",
            requires_secondary_approval=True,
            signed_off_by="reviewer-1",
            revision_at_sign_off="1",
            revision_verified=True,
            action_count=1,
        ),
        ReviewCommand(type="approve", actor_id="approver-2"),
    )
    assert approved.completed and approved.outcome == "changes_completed"


def test_completed_reviews_are_immutable() -> None:
    with pytest.raises(ReviewWorkflowError) as err:
        apply_review_command(_state(status="completed"), ReviewCommand(type="start"))
    assert err.value.error == "review_completed"


def test_anniversary_schedule_preserves_due_when_late() -> None:
    completed_at = dt.datetime(2026, 6, 20, 15, 0, tzinfo=dt.UTC)
    result = calculate_next_review_schedule(
        previous_due_next=dt.date(2025, 6, 15),
        review_frequency_days=365,
        completed_at=completed_at,
    )
    assert result.mode == "anniversary_preserved"
    assert result.next_due_date is not None
    assert result.next_due_date > result.completed_date
    assert result.intervals_advanced >= 1


def test_schedule_from_completion_when_no_prior_due() -> None:
    completed_at = dt.datetime(2026, 1, 10, 12, 0, tzinfo=dt.UTC)
    result = calculate_next_review_schedule(
        previous_due_next=None,
        review_frequency_days=30,
        completed_at=completed_at,
    )
    assert result.mode == "from_completion_date"
    assert result.next_due_date == result.completed_date + dt.timedelta(days=30)
