"""Document Control API schemas."""

import datetime as dt
import uuid
from typing import Any, Literal

from pydantic import Field, model_validator

from app.core.schemas import CamelModel
from app.documents.name_util import parse_last_comma_first
from app.documents.reference import (
    MAX_ARCHIVE_REASON,
    MAX_CLASSIFICATION_CODE_LENGTH,
    MAX_CLASSIFICATION_DESCRIPTION,
    MAX_CLASSIFICATION_NAME,
    MAX_DEPARTMENT_CODE_LENGTH,
    MAX_DEPARTMENT_DESCRIPTION,
    MAX_DEPARTMENT_NAME,
    MAX_DOCUMENT_NOTES,
    MAX_DOCUMENT_NUMBER,
    MAX_DOCUMENT_OWNER,
    MAX_DOCUMENT_REVISION,
    MAX_DOCUMENT_TITLE,
    MAX_EMPLOYEE_EMAIL,
    MAX_EMPLOYEE_FIRST_NAME,
    MAX_EMPLOYEE_FULL_NAME,
    MAX_EMPLOYEE_LAST_NAME,
    MAX_EMPLOYEE_NUMBER,
    MAX_EMPLOYEE_ORGANIZATION,
    MAX_EXCUSED_REASON,
    MAX_EXTERNAL_SOURCE_ID,
    MAX_FUNCTIONAL_AREA,
    MAX_REVIEW_GROUP_DESCRIPTION,
    MAX_REVIEW_GROUP_NAME,
    MAX_SCHEDULE_CHANGE_REASON,
    MAX_SHAREPOINT_URL,
    MAX_SOURCE_ID,
    ReviewAssignmentStatus,
    ReviewFrequencyUnit,
)

ActiveFilter = Literal["all", "active", "inactive"]
DocumentStatusFilter = Literal["all", "draft", "active", "inactive", "archived"]
ReviewComplianceFilter = Literal["all", "current", "due_soon", "overdue", "unscheduled"]


class DepartmentOut(CamelModel):
    id: int
    code: str
    name: str
    description: str | None = None
    active: bool
    display_order: int


class DepartmentListOut(CamelModel):
    departments: list[DepartmentOut]


class DepartmentCreate(CamelModel):
    name: str = Field(min_length=1, max_length=MAX_DEPARTMENT_NAME)
    code: str = Field(min_length=2, max_length=MAX_DEPARTMENT_CODE_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_DEPARTMENT_DESCRIPTION)
    display_order: int = Field(ge=0, default=0)


class DepartmentUpdate(CamelModel):
    name: str = Field(min_length=1, max_length=MAX_DEPARTMENT_NAME)
    description: str | None = Field(default=None, max_length=MAX_DEPARTMENT_DESCRIPTION)
    display_order: int = Field(ge=0)


class DocumentTypeOut(CamelModel):
    code: str
    name: str
    is_default: bool = False


class DocumentTypeListOut(CamelModel):
    document_types: list[DocumentTypeOut]
    default_code: str = Field(description="Default type for document creation.")


class ClassificationOut(CamelModel):
    id: int
    code: str
    name: str
    description: str | None = None
    active: bool
    display_order: int


class ClassificationListOut(CamelModel):
    classifications: list[ClassificationOut]


class ClassificationCreate(CamelModel):
    name: str = Field(min_length=1, max_length=MAX_CLASSIFICATION_NAME)
    code: str = Field(min_length=2, max_length=MAX_CLASSIFICATION_CODE_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_CLASSIFICATION_DESCRIPTION)
    display_order: int = Field(ge=0, default=0)


class ClassificationUpdate(CamelModel):
    name: str = Field(min_length=1, max_length=MAX_CLASSIFICATION_NAME)
    description: str | None = Field(default=None, max_length=MAX_CLASSIFICATION_DESCRIPTION)
    display_order: int = Field(ge=0)


class SetupOut(CamelModel):
    """Module readiness without fabricated compliance metrics."""

    schema_ready: bool
    department_count: int
    active_department_count: int
    document_register_ready: bool = False
    reviews_ready: bool = False
    reports_ready: bool = False
    default_document_type: str


class ControlledDocumentOut(CamelModel):
    id: int
    document_number: str
    title: str
    document_type: str
    document_type_label: str
    department_id: int
    department_code: str
    department_name: str
    classification_id: int | None = None
    classification_code: str | None = None
    classification_name: str | None = None
    revision: str | None = None
    revision_label: str
    revision_effective_date: dt.date | None = None
    review_frequency_days: int | None = None
    review_frequency_unit: ReviewFrequencyUnit = "days"
    review_frequency_label: str
    due_next: dt.date | None = None
    last_completed_on: dt.date | None = None
    document_owner: str
    sharepoint_url: str | None = None
    notes: str | None = None
    status: str
    status_label: str
    source: str
    source_id: str | None = None
    metadata_verification_status: str = "verified"
    metadata_verification_status_label: str = "Verified"
    metadata_issues: list[str] = Field(default_factory=list)
    metadata_issue_labels: list[str] = Field(default_factory=list)
    metadata_verified_at: dt.datetime | None = None
    metadata_verified_by: str | None = None
    requires_secondary_approval: bool = False
    version: int
    review_compliance: str
    review_compliance_label: str
    archived_at: dt.datetime | None = None
    archive_reason: str | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class ControlledDocumentListOut(CamelModel):
    documents: list[ControlledDocumentOut]


class ControlledDocumentCreate(CamelModel):
    document_number: str = Field(min_length=1, max_length=MAX_DOCUMENT_NUMBER)
    title: str = Field(min_length=1, max_length=MAX_DOCUMENT_TITLE)
    department_id: int = Field(ge=1)
    document_type: str = Field(min_length=1, max_length=50)
    classification_id: int | None = Field(default=None, ge=1)
    revision: str | None = Field(default=None, max_length=MAX_DOCUMENT_REVISION)
    revision_effective_date: dt.date | None = None
    review_frequency_days: int | None = Field(default=365, ge=1)
    review_frequency_unit: ReviewFrequencyUnit = "days"
    due_next: dt.date | None = None
    last_completed_on: dt.date | None = None
    document_owner: str = Field(min_length=1, max_length=MAX_DOCUMENT_OWNER)
    sharepoint_url: str | None = Field(default=None, max_length=MAX_SHAREPOINT_URL)
    notes: str | None = Field(default=None, max_length=MAX_DOCUMENT_NOTES)
    status: str = Field(default="active", max_length=20)
    source: str = Field(default="manual", max_length=20)
    source_id: str | None = Field(default=None, max_length=MAX_SOURCE_ID)
    metadata_verification_status: str | None = Field(default=None, max_length=32)
    metadata_issues: list[str] | None = None
    requires_secondary_approval: bool = False


class ControlledDocumentUpdate(CamelModel):
    version: int = Field(ge=1)
    document_number: str = Field(min_length=1, max_length=MAX_DOCUMENT_NUMBER)
    title: str = Field(min_length=1, max_length=MAX_DOCUMENT_TITLE)
    department_id: int = Field(ge=1)
    document_type: str = Field(min_length=1, max_length=50)
    classification_id: int | None = Field(default=None, ge=1)
    revision: str | None = Field(default=None, max_length=MAX_DOCUMENT_REVISION)
    revision_effective_date: dt.date | None = None
    review_frequency_days: int | None = Field(default=None, ge=1)
    review_frequency_unit: ReviewFrequencyUnit = "days"
    due_next: dt.date | None = None
    last_completed_on: dt.date | None = None
    document_owner: str = Field(min_length=1, max_length=MAX_DOCUMENT_OWNER)
    sharepoint_url: str | None = Field(default=None, max_length=MAX_SHAREPOINT_URL)
    notes: str | None = Field(default=None, max_length=MAX_DOCUMENT_NOTES)
    status: str = Field(min_length=1, max_length=20)
    requires_secondary_approval: bool = False
    schedule_change_reason: str | None = Field(default=None, max_length=MAX_SCHEDULE_CHANGE_REASON)
    confirm_metadata_verification: bool = False


class ControlledDocumentArchive(CamelModel):
    version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=MAX_ARCHIVE_REASON)


class ControlledDocumentRestore(CamelModel):
    version: int = Field(ge=1)


class ControlledDocumentConfirmMetadata(CamelModel):
    version: int = Field(ge=1)


class NextStepPrimaryActionOut(CamelModel):
    code: str
    label: str
    disabled: bool = False


class NextStepOut(CamelModel):
    code: str
    title: str
    description: str
    blocked_reason: str | None = None
    primary_action: NextStepPrimaryActionOut | None = None


class DocumentReviewActionOut(CamelModel):
    id: int
    description: str
    existing_wording: str | None = None
    proposed_change: str | None = None
    reason_for_change: str | None = None
    status: str
    status_label: str
    resolution_notes: str | None = None
    resolved_by: str | None = None
    resolved_at: dt.datetime | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class ReviewGroupAssignmentOut(CamelModel):
    id: int
    review_id: int
    round_id: int
    group_id: int
    group_code: str
    group_name: str
    shift: str
    shift_label: str
    function: str
    function_label: str
    active: bool
    assigned_at: dt.datetime
    removed_at: dt.datetime | None = None
    expanded_member_count: int = 0


class ReviewEmployeeAssignmentOut(CamelModel):
    id: int
    review_id: int
    round_id: int
    group_assignment_id: int | None = None
    source_group_id: int | None = None
    employee_id: int
    employee_public_id: uuid.UUID
    employee_number: str | None = None
    full_name: str
    employment_organization: str | None = None
    source_system: str
    shift: str | None = None
    functional_area: str | None = None
    group_code: str | None = None
    group_name: str | None = None
    status: ReviewAssignmentStatus
    status_label: str
    excused_reason: str | None = None
    completed_at: dt.datetime | None = None
    status_changed_at: dt.datetime
    email: str | None = None
    email_available: bool = False
    email_origin: str | None = None
    email_verified: bool = False
    notification_eligible: bool = False
    notification_status: str = "not_requested"
    notification_status_label: str = "Not requested"
    notified_email: str | None = None
    notified_at: dt.datetime | None = None
    notification_error: str | None = None


class ReviewAssignmentSummaryOut(CamelModel):
    pending: int = 0
    completed: int = 0
    excused: int = 0
    total: int = 0


class ReviewRoundSopCopyOut(CamelModel):
    """Metadata for a manually uploaded SOP copy retained for one review round."""

    id: int
    review_id: int
    round_id: int
    original_filename: str
    content_type: str
    file_extension: str
    byte_size: int
    user_confirmed_revision: str | None = None
    status: str
    error_message: str | None = None
    uploaded_at: dt.datetime
    uploaded_by: str
    complete_packet_ready: bool = False


class ReviewRoundSopUploadIn(CamelModel):
    """In-memory SOP upload. Bytes are written to the evidence directory, not PostgreSQL."""

    file_name: str = Field(min_length=1, max_length=255)
    file_base64: str = Field(min_length=1)
    confirmed_current_copy: bool
    user_confirmed_revision: str | None = Field(default=None, max_length=80)


class ReviewRoundOut(CamelModel):
    id: int
    review_id: int
    round_number: int
    kind: str
    kind_label: str
    status: str
    status_label: str
    required: bool
    assignment_date: dt.date
    due_date: dt.date
    reused_from_round_id: int | None = None
    general_findings: str | None = None
    operator_feedback_summary: str | None = None
    additional_notes: str | None = None
    reviewer_notes: str | None = None
    closed_at: dt.datetime | None = None
    group_assignments: list[ReviewGroupAssignmentOut] = Field(default_factory=list)
    employee_assignments: list[ReviewEmployeeAssignmentOut] = Field(default_factory=list)
    assignment_summary: ReviewAssignmentSummaryOut = Field(
        default_factory=ReviewAssignmentSummaryOut
    )
    sop_copy: ReviewRoundSopCopyOut | None = None


class DocumentReviewOut(CamelModel):
    id: int
    document_id: int
    document_number: str
    document_title: str
    document_type: str
    department_code: str
    department_name: str
    document_revision: str | None = None
    document_revision_label: str
    sharepoint_url: str | None = None
    status: str
    status_label: str
    assigned_reviewer_user_id: str
    assigned_reviewer_name: str
    due_date: dt.date
    started_at: dt.datetime | None = None
    frequency_days_snapshot: int | None = None
    frequency_unit_snapshot: ReviewFrequencyUnit = "days"
    frequency_label: str = ""
    outcome: str | None = None
    outcome_label: str | None = None
    general_findings: str | None = None
    operator_feedback_summary: str | None = None
    additional_notes: str | None = None
    reviewer_notes: str | None = None
    revision_at_sign_off: str | None = None
    revision_verified: bool
    signed_off_by: str | None = None
    signed_off_by_name: str | None = None
    signed_off_at: dt.datetime | None = None
    requires_secondary_approval: bool
    secondary_approver: str | None = None
    secondary_approver_name: str | None = None
    secondary_approved_at: dt.datetime | None = None
    completed_at: dt.datetime | None = None
    open_action_count: int
    action_count: int
    actions: list[DocumentReviewActionOut] = Field(default_factory=list)
    group_assignments: list[ReviewGroupAssignmentOut] = Field(default_factory=list)
    employee_assignments: list[ReviewEmployeeAssignmentOut] = Field(default_factory=list)
    assignment_summary: ReviewAssignmentSummaryOut = Field(
        default_factory=ReviewAssignmentSummaryOut
    )
    review_rounds: list[ReviewRoundOut] = Field(default_factory=list)
    current_round_id: int | None = None
    next_step: NextStepOut
    version: int
    created_at: dt.datetime
    updated_at: dt.datetime


class ReviewGroupAssignIn(CamelModel):
    version: int = Field(ge=1)
    group_ids: list[int] = Field(min_length=1, max_length=50)


class ShiftFunctionPairIn(CamelModel):
    """Dynamic shift × function filter without creating a new review group."""

    shift: str = Field(min_length=1, max_length=8)
    function: str = Field(min_length=1, max_length=32)


class AssignmentSelectionIn(CamelModel):
    """Roster participants: groups, dynamic filters, and/or individuals."""

    group_ids: list[int] = Field(default_factory=list, max_length=50)
    shifts: list[str] = Field(default_factory=list, max_length=8)
    functions: list[str] = Field(default_factory=list, max_length=8)
    shift_function_pairs: list[ShiftFunctionPairIn] = Field(
        default_factory=list, max_length=50
    )
    employee_ids: list[int] = Field(default_factory=list, max_length=200)


class AssignmentPreviewIn(AssignmentSelectionIn):
    assignment_date: dt.date | None = None
    due_date: dt.date | None = None


class AssignmentPreviewEmployeeOut(CamelModel):
    id: int
    full_name: str
    employee_number: str | None = None
    shift: str | None = None
    shift_label: str | None = None
    functional_area: str | None = None
    email: str | None = None
    email_available: bool = False
    email_origin: str | None = None
    email_verified: bool = False
    notification_eligible: bool = False
    active: bool = True


class AssignmentPreviewOut(CamelModel):
    selection_labels: list[str] = Field(default_factory=list)
    unique_employee_count: int = 0
    with_email_count: int = 0
    without_email_count: int = 0
    unverified_generated_count: int = 0
    assignment_date: str | None = None
    due_date: str | None = None
    employees: list[AssignmentPreviewEmployeeOut] = Field(default_factory=list)
    group_ids: list[int] = Field(default_factory=list)
    shifts: list[str] = Field(default_factory=list)
    functions: list[str] = Field(default_factory=list)
    employee_ids: list[int] = Field(default_factory=list)


class ReviewRoundCreate(CamelModel):
    version: int = Field(ge=1)
    assignment_date: dt.date
    due_date: dt.date
    group_ids: list[int] = Field(default_factory=list, max_length=50)
    shifts: list[str] = Field(default_factory=list, max_length=8)
    functions: list[str] = Field(default_factory=list, max_length=8)
    shift_function_pairs: list[ShiftFunctionPairIn] = Field(
        default_factory=list, max_length=50
    )
    employee_ids: list[int] = Field(default_factory=list, max_length=200)
    notify: bool = True


class ReviewRoundAssignees(CamelModel):
    version: int = Field(ge=1)
    group_ids: list[int] = Field(default_factory=list, max_length=50)
    shifts: list[str] = Field(default_factory=list, max_length=8)
    functions: list[str] = Field(default_factory=list, max_length=8)
    shift_function_pairs: list[ShiftFunctionPairIn] = Field(
        default_factory=list, max_length=50
    )
    employee_ids: list[int] = Field(default_factory=list, max_length=200)
    notify: bool = True


class ReviewRoundFollowUp(CamelModel):
    version: int = Field(ge=1)
    assignment_date: dt.date
    due_date: dt.date
    reuse_previous: bool = False
    group_ids: list[int] = Field(default_factory=list, max_length=50)
    shifts: list[str] = Field(default_factory=list, max_length=8)
    functions: list[str] = Field(default_factory=list, max_length=8)
    shift_function_pairs: list[ShiftFunctionPairIn] = Field(
        default_factory=list, max_length=50
    )
    employee_ids: list[int] = Field(default_factory=list, max_length=200)
    notify: bool = True


class ConfirmReviewAssignmentsIn(CamelModel):
    """Create/expand roster assignments and optionally queue notifications."""

    version: int = Field(ge=1)
    confirm: bool = False
    assignment_date: dt.date | None = None
    due_date: dt.date | None = None
    group_ids: list[int] = Field(default_factory=list, max_length=50)
    shifts: list[str] = Field(default_factory=list, max_length=8)
    functions: list[str] = Field(default_factory=list, max_length=8)
    shift_function_pairs: list[ShiftFunctionPairIn] = Field(
        default_factory=list, max_length=50
    )
    employee_ids: list[int] = Field(default_factory=list, max_length=200)
    notify: bool = True


class ReviewEmployeeAssignmentUpdate(CamelModel):
    version: int = Field(ge=1)
    status: ReviewAssignmentStatus
    excused_reason: str | None = Field(default=None, max_length=MAX_EXCUSED_REASON)


class DocumentReviewListOut(CamelModel):
    reviews: list[DocumentReviewOut]


class DocumentReviewCreate(CamelModel):
    assigned_reviewer_user_id: str = Field(min_length=1, max_length=64)
    due_date: dt.date | None = None
    # Optional assignment instructions shown to coordinators / retained on the review.
    additional_notes: str | None = Field(default=None, max_length=5000)
    # Optional initial employee review round (DOCCTRL-086 / rounds).
    group_ids: list[int] = Field(default_factory=list, max_length=50)
    shifts: list[str] = Field(default_factory=list, max_length=8)
    functions: list[str] = Field(default_factory=list, max_length=8)
    shift_function_pairs: list[ShiftFunctionPairIn] = Field(
        default_factory=list, max_length=50
    )
    employee_ids: list[int] = Field(default_factory=list, max_length=200)
    # When true and assignees are present, queue outbox notifications after assign.
    notify: bool = True


class DocumentReviewVersioned(CamelModel):
    version: int = Field(ge=1)


class DocumentReviewFeedbackUpdate(CamelModel):
    version: int = Field(ge=1)
    general_findings: str | None = Field(default=None, max_length=5000)
    operator_feedback_summary: str | None = Field(default=None, max_length=5000)
    additional_notes: str | None = Field(default=None, max_length=5000)
    reviewer_notes: str | None = Field(default=None, max_length=5000)


class DocumentReviewActionCreate(CamelModel):
    version: int = Field(ge=1)
    description: str = Field(min_length=1, max_length=4000)
    existing_wording: str | None = Field(default=None, max_length=4000)
    proposed_change: str | None = Field(default=None, max_length=4000)
    reason_for_change: str | None = Field(default=None, max_length=4000)


class DocumentReviewActionResolve(CamelModel):
    version: int = Field(ge=1)
    resolution_notes: str = Field(min_length=1, max_length=4000)


class DocumentReviewSignOff(CamelModel):
    version: int = Field(ge=1)
    revision: str = Field(min_length=1, max_length=50)
    revision_acknowledged: bool


class DocumentReviewApprove(CamelModel):
    version: int = Field(ge=1)


class DocumentReviewReassign(CamelModel):
    version: int = Field(ge=1)
    assigned_reviewer_user_id: str = Field(min_length=1, max_length=64)


class ReviewTrackerItemOut(CamelModel):
    document_id: int
    document_number: str
    title: str
    document_type: str
    department_code: str
    department_name: str
    review_frequency_days: int | None = None
    due_next: dt.date | None = None
    last_completed_on: dt.date | None = None
    review_compliance: str
    review_compliance_label: str
    days_until_due: int | None = None
    days_overdue: int | None = None
    sharepoint_url: str | None = None
    open_review_id: int | None = None
    open_review_status: str | None = None
    open_review_status_label: str | None = None
    assigned_reviewer_user_id: str | None = None
    assigned_reviewer_name: str | None = None
    review_due_date: dt.date | None = None


class ReviewTrackerOut(CamelModel):
    items: list[ReviewTrackerItemOut]


REVIEW_PLAN_STATUSES = ("draft", "ready", "active", "canceled")
ReviewPlanStatus = Literal["draft", "ready", "active", "canceled"]
ReviewPlanBoardFilter = Literal[
    "all",
    "due_14",
    "due_30",
    "overdue",
    "unplanned",
    "draft",
    "ready",
    "active_reviews",
]


class ReviewPlanSelectionIn(AssignmentSelectionIn):
    """Proposed roster selection stored on a plan (no snapshots until activation)."""


class ReviewPlanCreate(CamelModel):
    document_id: int = Field(ge=1)
    coordinator_user_id: str = Field(min_length=1, max_length=64)
    tentative_assignment_date: dt.date | None = None
    tentative_due_date: dt.date | None = None
    planning_remarks: str | None = Field(default=None, max_length=5000)
    status: ReviewPlanStatus = "draft"
    group_ids: list[int] = Field(default_factory=list, max_length=50)
    shifts: list[str] = Field(default_factory=list, max_length=8)
    functions: list[str] = Field(default_factory=list, max_length=8)
    shift_function_pairs: list[ShiftFunctionPairIn] = Field(
        default_factory=list, max_length=50
    )
    employee_ids: list[int] = Field(default_factory=list, max_length=200)


class ReviewPlanUpdate(CamelModel):
    coordinator_user_id: str | None = Field(default=None, min_length=1, max_length=64)
    tentative_assignment_date: dt.date | None = None
    tentative_due_date: dt.date | None = None
    planning_remarks: str | None = Field(default=None, max_length=5000)
    status: ReviewPlanStatus | None = None
    group_ids: list[int] | None = Field(default=None, max_length=50)
    shifts: list[str] | None = Field(default=None, max_length=8)
    functions: list[str] | None = Field(default=None, max_length=8)
    shift_function_pairs: list[ShiftFunctionPairIn] | None = Field(
        default=None, max_length=50
    )
    employee_ids: list[int] | None = Field(default=None, max_length=200)


class ReviewPlanActivateIn(CamelModel):
    confirmed: bool
    notify: bool = True


class ReviewPlanOut(CamelModel):
    id: int
    document_id: int
    document_number: str
    document_title: str
    document_revision: str | None = None
    document_revision_label: str
    department_code: str
    sharepoint_url: str | None = None
    due_next: dt.date | None = None
    review_compliance: str | None = None
    review_compliance_label: str | None = None
    days_until_due: int | None = None
    days_overdue: int | None = None
    coordinator_user_id: str
    coordinator_name: str
    tentative_assignment_date: dt.date
    tentative_due_date: dt.date
    planning_remarks: str | None = None
    status: str
    status_label: str
    selection: AssignmentSelectionIn
    selection_labels: list[str] = Field(default_factory=list)
    proposed_reviewer_count: int = 0
    email_ready_count: int = 0
    missing_email_count: int = 0
    open_review_id: int | None = None
    open_review_warning: bool = False
    packet_status: str = "planning_preview"
    packet_status_label: str = "Planning preview available"
    activated_at: dt.datetime | None = None
    activated_review_id: int | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class ReviewPlanListOut(CamelModel):
    plans: list[ReviewPlanOut]


class ReviewPlanBoardRowOut(CamelModel):
    """Unified Production planning queue row (document and/or plan)."""

    key: str
    kind: Literal["unplanned", "plan", "active_review"]
    document_id: int
    document_number: str
    document_title: str
    due_next: dt.date | None = None
    review_compliance: str
    review_compliance_label: str
    days_until_due: int | None = None
    days_overdue: int | None = None
    sharepoint_url: str | None = None
    plan_id: int | None = None
    plan_status: str | None = None
    plan_status_label: str | None = None
    tentative_assignment_date: dt.date | None = None
    tentative_due_date: dt.date | None = None
    coordinator_user_id: str | None = None
    coordinator_name: str | None = None
    selection_labels: list[str] = Field(default_factory=list)
    proposed_reviewer_count: int | None = None
    packet_status: str
    packet_status_label: str
    open_review_id: int | None = None
    open_review_status: str | None = None
    primary_action: str
    primary_action_label: str


class ReviewPlanBoardOut(CamelModel):
    rows: list[ReviewPlanBoardRowOut]
    counts: dict[str, int] = Field(default_factory=dict)


class EligibleReviewerOut(CamelModel):
    id: str
    name: str
    email: str


class EligibleReviewerListOut(CamelModel):
    reviewers: list[EligibleReviewerOut]


class DashboardKpisOut(CamelModel):
    total_active: int
    current: int
    due_soon: int
    overdue: int
    unscheduled: int
    awaiting_approval: int
    # Active documents with no open review cycle (Production assignment planning).
    awaiting_assignment: int = 0


class ComplianceSliceOut(CamelModel):
    code: str
    label: str
    count: int
    percent: float


class MonthCountOut(CamelModel):
    year: int
    month: int
    label: str
    count: int


class DepartmentComplianceOut(CamelModel):
    department_id: int
    code: str
    name: str
    current: int
    due_soon: int
    overdue: int
    unscheduled: int
    total: int


class DashboardDocumentItemOut(CamelModel):
    document_id: int
    document_number: str
    title: str
    document_type: str
    department_id: int
    department_code: str
    department_name: str
    classification_id: int | None = None
    review_frequency_days: int | None = None
    due_next: dt.date | None = None
    last_completed_on: dt.date | None = None
    review_compliance: str
    review_compliance_label: str
    days_until_due: int | None = None
    days_overdue: int | None = None
    sharepoint_url: str | None = None
    open_review_id: int | None = None
    open_review_status: str | None = None
    open_review_status_label: str | None = None
    assigned_reviewer_user_id: str | None = None
    assigned_reviewer_name: str | None = None
    review_due_date: dt.date | None = None


class ComplianceDashboardOut(CamelModel):
    as_of: dt.date
    due_soon_days: int
    kpis: DashboardKpisOut
    compliance: list[ComplianceSliceOut]
    upcoming_by_month: list[MonthCountOut]
    by_department: list[DepartmentComplianceOut]
    completion_trend: list[MonthCountOut]
    items: list[DashboardDocumentItemOut]


ImportDisposition = Literal[
    "new_document",
    "potential_update",
    "duplicate_in_workbook",
    "manual_review",
]
DepartmentMappingStatus = Literal["mapped", "override", "unmapped", "conflict"]


class ImportColumnMapping(CamelModel):
    department: str | None = None
    document_number: str | None = None
    revision: str | None = None
    document_type: str | None = None
    title: str | None = None
    owner: str | None = None
    effective_date: str | None = None
    frequency: str | None = None
    next_review_date: str | None = None
    document_status: str | None = None
    notes: str | None = None
    classification: str | None = None


class ImportRowResolution(CamelModel):
    """Session-only correction for one workbook row. Nothing is persisted."""

    department_code: str | None = Field(default=None, max_length=16)
    classification_id: int | None = Field(default=None, ge=1)
    acknowledge_nonstandard: bool = False
    accept_proposed_mapping: bool = False
    accept_metadata_exceptions: bool = False
    review_frequency_days: int | None = Field(default=None, ge=1)
    review_frequency_unit: ReviewFrequencyUnit | None = None
    confirm_frequency: bool = False
    due_next: dt.date | None = None
    confirm_schedule: bool = False
    status: str | None = Field(default=None, max_length=32)
    reason: str | None = Field(default=None, max_length=1000)


class ImportPreviewOptions(CamelModel):
    """Caller corrections applied during preview. Nothing here is saved."""

    column_mapping: ImportColumnMapping | None = None
    department_overrides: dict[str, str] = Field(default_factory=dict)
    classification_overrides: dict[str, int] = Field(default_factory=dict)
    # Excel row number as string → resolution. Session-only.
    row_resolutions: dict[str, ImportRowResolution] = Field(default_factory=dict)


class ImportUploadIn(ImportPreviewOptions):
    """In-memory workbook. The service discards the bytes after the preview."""

    file_name: str = Field(min_length=1, max_length=200)
    file_base64: str = Field(min_length=1)


class ImportWarningOut(CamelModel):
    code: str
    message: str


class ImportCatalogChoice(CamelModel):
    id: int
    code: str
    name: str
    active: bool


class ImportPreviewRowOut(CamelModel):
    excel_row: int
    disposition: ImportDisposition
    document_number: str | None = None
    title: str | None = None
    revision: str | None = None
    document_type: str | None = None
    document_type_label: str | None = None
    workbook_department: str | None = None
    detected_prefix: str | None = None
    nonstandard_document_number: bool = False
    department_id: int | None = None
    department_code: str | None = None
    department_name: str | None = None
    department_mapping: DepartmentMappingStatus
    classification_id: int | None = None
    classification_code: str | None = None
    classification_name: str | None = None
    mapping_status: DepartmentMappingStatus
    owner: str | None = None
    effective_date: dt.date | None = None
    review_frequency_days: int | None = None
    review_frequency_unit: str | None = None
    frequency_label: str | None = None
    due_next: dt.date | None = None
    status: str | None = None
    notes: str | None = None
    matched_document_id: int | None = None
    matched_document_notes: str | None = None
    notes_changed: bool = False
    matches_register: bool = False
    duplicate_in_workbook: bool = False
    warnings: list[ImportWarningOut] = Field(default_factory=list)
    exception_types: list[str] = Field(default_factory=list)
    metadata_issues: list[str] = Field(default_factory=list)
    needs_metadata_verification: bool = False
    resolution_status: Literal["clear", "unresolved", "resolved"] = "clear"
    import_ready: bool = False
    resolution_reason: str | None = None
    resolved_fields: list[str] = Field(default_factory=list)


class ImportPreviewSummaryOut(CamelModel):
    total_rows: int
    valid_records: int
    attention_records: int
    potential_duplicates: int
    missing_required: int
    department_exceptions: int
    frequency_exceptions: int
    mapping_conflicts: int = 0
    unknown_prefixes: int = 0
    nonstandard_numbers: int = 0
    unresolved_exceptions: int = 0
    resolved_exceptions: int = 0
    import_ready_records: int = 0


class ImportPreviewOut(CamelModel):
    sheet_name: str
    headers: list[str]
    column_mapping: ImportColumnMapping
    notices: list[ImportWarningOut]
    summary: ImportPreviewSummaryOut
    departments: list[ImportCatalogChoice]
    classifications: list[ImportCatalogChoice]
    rows: list[ImportPreviewRowOut]
    persisted: bool = False


class ImportApprovalSummaryOut(CamelModel):
    total_rows: int
    new_documents: int
    existing_documents: int
    potential_updates: int
    excluded_records: int
    duplicate_records: int
    import_ready_records: int
    approved_creates: int
    approved_updates: int
    requires_attention: int


class ImportApprovalCreateIn(ImportUploadIn):
    """Create a short-lived approval bound to this workbook and resolutions."""

    approved_excel_rows: list[int] = Field(min_length=1)


class ImportApprovalOut(CamelModel):
    approval_id: uuid.UUID
    status: Literal["pending", "used", "expired", "invalidated"]
    source_file_name: str
    source_sha256: str
    source_worksheet: str
    expires_at: dt.datetime
    approved_excel_rows: list[int]
    summary: ImportApprovalSummaryOut


class ImportExecuteIn(ImportUploadIn):
    """Re-upload the approved workbook to execute the import."""

    confirm: bool = False


class ImportRunOut(CamelModel):
    run_id: uuid.UUID
    approval_id: uuid.UUID | None = None
    source_file_name: str
    source_worksheet: str
    initiated_by: str
    started_at: dt.datetime
    finished_at: dt.datetime
    status: Literal["applied", "failed", "nothing_to_apply"]
    analyzed_count: int
    created_count: int
    updated_count: int
    skipped_count: int
    rejected_count: int
    messages: list[dict[str, Any]] = Field(default_factory=list)


class ImportRunRowOut(CamelModel):
    excel_row: int
    disposition: str
    outcome: Literal["created", "updated", "skipped", "rejected", "excluded"]
    document_id: int | None = None
    document_number: str | None = None
    title: str | None = None
    matched_document_id: int | None = None
    original_source_document_number: str | None = None
    message: str | None = None
    lineage: dict[str, Any] = Field(default_factory=dict)


class ImportRunDetailOut(ImportRunOut):
    rows: list[ImportRunRowOut] = Field(default_factory=list)


class ImportRunListOut(CamelModel):
    items: list[ImportRunOut] = Field(default_factory=list)


# --- OperatorHub SOP connector (DOCCTRL-090) ---


class OperatorHubRowResolution(CamelModel):
    """Session-only correction for one OperatorHub SOP. Nothing is persisted."""

    title: str | None = Field(default=None, max_length=MAX_DOCUMENT_TITLE)
    review_frequency_days: int | None = Field(default=None, ge=1)
    confirm_frequency: bool = False
    due_next: dt.date | None = None
    confirm_schedule: bool = False
    sharepoint_url: str | None = Field(default=None, max_length=MAX_SHAREPOINT_URL)
    status: str | None = Field(default=None, max_length=32)
    acknowledge_unusual_number: bool = False
    acknowledge_number_conflict: bool = False
    reason: str | None = Field(default=None, max_length=1000)


class OperatorHubPreviewIn(CamelModel):
    row_resolutions: dict[str, OperatorHubRowResolution] = Field(default_factory=dict)


class OperatorHubPreviewRowOut(CamelModel):
    excel_row: int
    source_id: str
    sop_uuid: str
    disposition: ImportDisposition
    document_number: str | None = None
    title: str | None = None
    revision: str | None = None
    document_type: str | None = None
    department_id: int | None = None
    department_code: str | None = None
    department_name: str | None = None
    review_frequency_days: int | None = None
    review_frequency_unit: str | None = None
    due_next: dt.date | None = None
    sharepoint_url: str | None = None
    status: str | None = None
    notes: str | None = None
    plant_area_codes: list[str] = Field(default_factory=list)
    matched_document_id: int | None = None
    match_via: str | None = None
    matches_register: bool = False
    warnings: list[ImportWarningOut] = Field(default_factory=list)
    exception_types: list[str] = Field(default_factory=list)
    resolution_status: Literal["clear", "unresolved", "resolved"] = "clear"
    import_ready: bool = False
    resolution_reason: str | None = None


class OperatorHubPreviewSummaryOut(CamelModel):
    total_rows: int
    import_ready_records: int
    attention_records: int
    new_documents: int
    potential_updates: int
    manual_review: int
    missing_revision: int
    missing_title: int
    missing_due_next: int
    missing_sharepoint_url: int
    unusual_document_numbers: int
    duplicate_conflicts: int


class OperatorHubPreviewOut(CamelModel):
    source_database: str
    source_worksheet: str
    source_sha256: str
    extracted_count: int
    destination_database: str
    destination_host: str | None = None
    destination_user: str | None = None
    department_code: str
    department_id: int
    department_name: str
    notices: list[ImportWarningOut] = Field(default_factory=list)
    summary: OperatorHubPreviewSummaryOut
    rows: list[OperatorHubPreviewRowOut]
    persisted: bool = False


class OperatorHubApprovalCreateIn(OperatorHubPreviewIn):
    approved_source_ids: list[str] = Field(min_length=1)


class OperatorHubExecuteIn(OperatorHubPreviewIn):
    approved_source_ids: list[str] = Field(min_length=1)
    confirm: bool = False


# --- OperatorHub employee roster connector (DOCCTRL-090C) ---

RosterImportDisposition = Literal[
    "new_employee",
    "potential_update",
    "duplicate_in_extract",
    "preserve_manual",
    "manual_review",
]


class OperatorHubRosterRowResolution(CamelModel):
    """Session-only correction for one OperatorHub employee. Nothing is persisted."""

    full_name: str | None = Field(default=None, max_length=MAX_EMPLOYEE_FULL_NAME)
    first_name: str | None = Field(default=None, max_length=MAX_EMPLOYEE_FIRST_NAME)
    last_name: str | None = Field(default=None, max_length=MAX_EMPLOYEE_LAST_NAME)
    employee_number: str | None = Field(default=None, max_length=MAX_EMPLOYEE_NUMBER)
    shift: str | None = Field(default=None, max_length=8)
    functional_area: str | None = Field(default=None, max_length=MAX_FUNCTIONAL_AREA)
    proposed_group_code: str | None = Field(default=None, max_length=32)
    apply_group_membership: bool = True
    confirm_group_change: bool = False
    confirm_email_overwrite: bool = False
    confirm_name_overwrite: bool = False
    active: bool | None = None
    reason: str | None = Field(default=None, max_length=1000)


class OperatorHubRosterPreviewIn(CamelModel):
    row_resolutions: dict[str, OperatorHubRosterRowResolution] = Field(default_factory=dict)


class OperatorHubRosterPreviewRowOut(CamelModel):
    excel_row: int
    source_id: str
    operatorhub_employee_uuid: str
    disposition: RosterImportDisposition
    employee_number: str | None = None
    full_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    original_imported_name: str | None = None
    name_parse_status: str | None = None
    current_first_name: str | None = None
    current_last_name: str | None = None
    current_full_name: str | None = None
    current_name_origin: str | None = None
    name_change: bool = False
    name_overwrite_requires_review: bool = False
    active: bool = True
    shift: str | None = None
    functional_area: str | None = None
    email: str | None = None
    current_email: str | None = None
    current_email_origin: str | None = None
    email_change: bool = False
    email_overwrite_requires_review: bool = False
    supervisor_designation: bool = False
    proposed_group_code: str | None = None
    proposed_group_id: int | None = None
    proposed_group_name: str | None = None
    apply_group_membership: bool = False
    current_group_codes: list[str] = Field(default_factory=list)
    matched_employee_id: int | None = None
    match_via: str | None = None
    warnings: list[ImportWarningOut] = Field(default_factory=list)
    exception_types: list[str] = Field(default_factory=list)
    resolution_status: Literal["clear", "unresolved", "resolved"] = "clear"
    import_ready: bool = False
    resolution_reason: str | None = None


class OperatorHubRosterPreviewSummaryOut(CamelModel):
    total_rows: int
    import_ready_records: int
    attention_records: int
    new_employees: int
    potential_updates: int
    manual_review: int
    inactive_employees: int
    missing_shift: int
    missing_function: int
    duplicate_employee_numbers: int
    preserve_manual: int
    group_changes_requiring_review: int
    email_changes: int = 0
    email_overwrites_requiring_review: int = 0
    missing_email: int = 0
    name_changes: int = 0
    name_overwrites_requiring_review: int = 0
    names_needing_review: int = 0


class OperatorHubRosterPreviewOut(CamelModel):
    source_database: str
    source_worksheet: str
    source_sha256: str
    extracted_count: int
    destination_database: str
    destination_host: str | None = None
    destination_user: str | None = None
    notices: list[ImportWarningOut] = Field(default_factory=list)
    summary: OperatorHubRosterPreviewSummaryOut
    rows: list[OperatorHubRosterPreviewRowOut]
    persisted: bool = False


class OperatorHubRosterApprovalCreateIn(OperatorHubRosterPreviewIn):
    approved_source_ids: list[str] = Field(min_length=1)


class OperatorHubRosterExecuteIn(OperatorHubRosterPreviewIn):
    approved_source_ids: list[str] = Field(min_length=1)
    confirm: bool = False


# --- Review roster / assignment groups (DOCCTRL-085) ---


class ReviewEmployeeOut(CamelModel):
    id: int
    employee_id: uuid.UUID
    employee_number: str | None = None
    full_name: str
    first_name: str | None = None
    last_name: str | None = None
    original_imported_name: str | None = None
    name_origin: str | None = None
    name_origin_label: str | None = None
    name_parse_status: str | None = None
    name_parse_status_label: str | None = None
    employment_organization: str | None = None
    source_system: str
    source_system_label: str
    external_source_id: str | None = None
    active: bool
    shift: str | None = None
    functional_area: str | None = None
    email: str | None = None
    email_origin: str | None = None
    email_origin_label: str | None = None
    email_available: bool = False
    email_verified: bool = False
    email_verification_label: str = "Unverified"
    notification_eligible: bool = False
    created_at: dt.datetime
    updated_at: dt.datetime


class ReviewEmployeeListOut(CamelModel):
    employees: list[ReviewEmployeeOut]


class GenerateMissingEmailsPreviewRowOut(CamelModel):
    employee_id: int
    employee_public_id: uuid.UUID
    employee_number: str | None = None
    full_name: str
    first_name: str | None = None
    last_name: str | None = None
    existing_email: str | None = None
    existing_email_origin: str | None = None
    existing_email_origin_label: str | None = None
    proposed_email: str | None = None
    validation_status: str
    validation_status_label: str
    validation_reason: str | None = None
    selectable: bool = False


class GenerateMissingEmailsPreviewOut(CamelModel):
    total_missing: int = 0
    proposable_count: int = 0
    ambiguous_count: int = 0
    conflict_count: int = 0
    rows: list[GenerateMissingEmailsPreviewRowOut] = Field(default_factory=list)


class GenerateMissingEmailApplyItemIn(CamelModel):
    employee_id: int = Field(alias="employeeId")
    email: str = Field(min_length=3, max_length=MAX_EMPLOYEE_EMAIL)


class GenerateMissingEmailsApplyIn(CamelModel):
    items: list[GenerateMissingEmailApplyItemIn] = Field(min_length=1)


class GenerateMissingEmailApplyResultOut(CamelModel):
    employee_id: int
    full_name: str
    email: str | None = None
    outcome: str
    outcome_label: str
    detail: str | None = None


class GenerateMissingEmailsApplyOut(CamelModel):
    applied_count: int = 0
    skipped_count: int = 0
    results: list[GenerateMissingEmailApplyResultOut] = Field(default_factory=list)


class VerifyEmployeeEmailIn(CamelModel):
    confirm: bool = False


class VerifyEmployeeEmailOut(CamelModel):
    employee: ReviewEmployeeOut


def _compat_employee_name_parts(data: Any) -> Any:
    """Accept legacy fullName-only payloads by deriving first/last when possible."""
    if not isinstance(data, dict):
        return data
    first = data.get("first_name", data.get("firstName"))
    last = data.get("last_name", data.get("lastName"))
    if first and last:
        return data
    full = (data.get("full_name") or data.get("fullName") or "").strip()
    if not full:
        return data
    if "," in full:
        parsed = parse_last_comma_first(full)
        if parsed.status == "ok" and parsed.first_name and parsed.last_name:
            next_data = dict(data)
            next_data.setdefault("first_name", parsed.first_name)
            next_data.setdefault("last_name", parsed.last_name)
            return next_data
    parts = full.split(None, 1)
    if len(parts) == 2:
        next_data = dict(data)
        next_data.setdefault("first_name", parts[0])
        next_data.setdefault("last_name", parts[1])
        return next_data
    if len(parts) == 1:
        # Single token is incomplete — surface as firstName validation, not silence.
        next_data = dict(data)
        next_data.setdefault("first_name", parts[0])
        next_data.setdefault("last_name", "")
        return next_data
    return data


class ReviewEmployeeCreate(CamelModel):
    first_name: str = Field(min_length=1, max_length=MAX_EMPLOYEE_FIRST_NAME)
    last_name: str = Field(min_length=1, max_length=MAX_EMPLOYEE_LAST_NAME)
    # Optional compatibility: used only to derive first/last when those are omitted.
    full_name: str | None = Field(default=None, max_length=MAX_EMPLOYEE_FULL_NAME)
    employee_number: str | None = Field(default=None, max_length=MAX_EMPLOYEE_NUMBER)
    employment_organization: str | None = Field(default=None, max_length=MAX_EMPLOYEE_ORGANIZATION)
    source_system: str = Field(min_length=1, max_length=32)
    external_source_id: str | None = Field(default=None, max_length=MAX_EXTERNAL_SOURCE_ID)
    shift: str | None = Field(default=None, max_length=8)
    functional_area: str | None = Field(default=None, max_length=MAX_FUNCTIONAL_AREA)
    email: str | None = Field(default=None, max_length=MAX_EMPLOYEE_EMAIL)

    @model_validator(mode="before")
    @classmethod
    def _derive_name_parts(cls, data: Any) -> Any:
        return _compat_employee_name_parts(data)


class ReviewEmployeeUpdate(CamelModel):
    first_name: str = Field(min_length=1, max_length=MAX_EMPLOYEE_FIRST_NAME)
    last_name: str = Field(min_length=1, max_length=MAX_EMPLOYEE_LAST_NAME)
    # Optional compatibility: used only to derive first/last when those are omitted.
    full_name: str | None = Field(default=None, max_length=MAX_EMPLOYEE_FULL_NAME)
    employee_number: str | None = Field(default=None, max_length=MAX_EMPLOYEE_NUMBER)
    employment_organization: str | None = Field(default=None, max_length=MAX_EMPLOYEE_ORGANIZATION)
    external_source_id: str | None = Field(default=None, max_length=MAX_EXTERNAL_SOURCE_ID)
    shift: str | None = Field(default=None, max_length=8)
    functional_area: str | None = Field(default=None, max_length=MAX_FUNCTIONAL_AREA)
    email: str | None = Field(default=None, max_length=MAX_EMPLOYEE_EMAIL)

    @model_validator(mode="before")
    @classmethod
    def _derive_name_parts(cls, data: Any) -> Any:
        return _compat_employee_name_parts(data)


class ConfirmAssignmentsNotifyIn(CamelModel):
    """Explicit confirmation before queueing SOP assignment notifications."""

    confirm: bool = False
    round_id: int | None = Field(default=None, alias="roundId")


class AssignmentNotifyRecipientOut(CamelModel):
    assignment_id: int
    employee_id: int
    full_name: str
    email: str | None = None
    shift: str | None = None
    functional_area: str | None = None
    outcome: str
    outcome_label: str
    detail: str | None = None


class ConfirmAssignmentsNotifyOut(CamelModel):
    review_id: int
    round_id: int
    round_number: int
    selected_count: int
    with_email_count: int
    paper_distribution_count: int
    unverified_generated_count: int = 0
    queued_count: int
    skipped_count: int
    sharepoint_url: str | None = None
    sharepoint_valid: bool
    workflow_enabled: bool
    recipients: list[AssignmentNotifyRecipientOut] = Field(default_factory=list)


class ConfirmReviewAssignmentsOut(CamelModel):
    review_id: int
    round_id: int
    round_number: int
    assigned_count: int
    selection_labels: list[str] = Field(default_factory=list)
    notification: ConfirmAssignmentsNotifyOut | None = None


class ReviewGroupOut(CamelModel):
    id: int
    code: str
    name: str
    shift: str
    shift_label: str
    function: str
    function_label: str
    active: bool
    description: str | None = None
    display_order: int
    member_count: int | None = None
    created_at: dt.datetime
    updated_at: dt.datetime


class ReviewGroupListOut(CamelModel):
    groups: list[ReviewGroupOut]


class ReviewGroupCreate(CamelModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=1, max_length=MAX_REVIEW_GROUP_NAME)
    shift: str = Field(min_length=1, max_length=8)
    function: str = Field(min_length=1, max_length=32)
    description: str | None = Field(default=None, max_length=MAX_REVIEW_GROUP_DESCRIPTION)
    display_order: int = Field(ge=0, default=0)


class ReviewGroupUpdate(CamelModel):
    name: str = Field(min_length=1, max_length=MAX_REVIEW_GROUP_NAME)
    shift: str = Field(min_length=1, max_length=8)
    function: str = Field(min_length=1, max_length=32)
    description: str | None = Field(default=None, max_length=MAX_REVIEW_GROUP_DESCRIPTION)
    display_order: int = Field(ge=0)


class ReviewGroupMemberOut(CamelModel):
    id: int
    group_id: int
    employee_id: int
    employee_public_id: uuid.UUID
    employee_number: str | None = None
    full_name: str
    source_system: str
    employee_active: bool
    active: bool
    joined_at: dt.datetime
    left_at: dt.datetime | None = None


class ReviewGroupDetailOut(ReviewGroupOut):
    members: list[ReviewGroupMemberOut] = Field(default_factory=list)


class ReviewGroupMemberAdd(CamelModel):
    employee_id: int = Field(ge=1)


class ReviewPacketTemplateOut(CamelModel):
    id: int
    code: str
    packet_title: str
    review_instructions: str | None = None
    show_shift: bool = True
    show_employee_name: bool = True
    show_employee_number: bool = True
    show_signature: bool = True
    show_completion_date: bool = True
    feedback_entries_per_page: int = 11
    default_extra_feedback_pages: int = 0
    show_moc_section: bool = True
    show_rfc_field: bool = True
    show_moc_number_field: bool = True
    show_training_id_field: bool = True
    updated_at: dt.datetime
    updated_by: str


class ReviewPacketTemplateUpdate(CamelModel):
    packet_title: str = Field(min_length=1, max_length=200)
    review_instructions: str | None = Field(default=None, max_length=2000)
    show_shift: bool = True
    show_employee_name: bool = True
    show_employee_number: bool = True
    show_signature: bool = True
    show_completion_date: bool = True
    feedback_entries_per_page: int = Field(default=11, ge=1, le=20)
    default_extra_feedback_pages: int = Field(default=0, ge=0, le=10)
    show_moc_section: bool = True
    show_rfc_field: bool = True
    show_moc_number_field: bool = True
    show_training_id_field: bool = True


class ReviewPacketTemplateResetIn(CamelModel):
    confirm: bool = False


class ReviewPacketTemplatePreviewIn(CamelModel):
    """Optional draft settings for Preview Changes without saving."""

    draft: ReviewPacketTemplateUpdate | None = None
    extra_feedback_pages: int | None = Field(default=None, ge=0, le=10)
