"""Document Control endpoints (``/documents``).

DOCCTRL-010: foundation reads. DOCCTRL-020: department administration.
DOCCTRL-030: controlled-document register. DOCCTRL-040: review lifecycle.
DOCCTRL-040A: eligible reviewer directory for assignment.
DOCCTRL-050: compliance dashboard.
DOCCTRL-060: review PDF packets and management reports.
"""

import base64
import datetime as dt
import logging
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.authorization import (
    UserPrincipal,
    ensure,
    require_all_permissions,
    require_any_permission,
    require_permission,
)
from app.core.permissions import Permission
from app.db.session import DatabaseNotConfiguredError, get_sessionmaker
from app.documents import (
    assignment_notifications,
    assignment_selection,
    assignment_service,
    classification_service,
    dashboard_service,
    import_preview,
    import_service,
    operatorhub_import,
    operatorhub_roster_import,
    packet_evidence_service,
    packet_template_service,
    register_service,
    review_export,
    review_plan_service,
    review_round_service,
    review_service,
    roster_service,
    service,
)
from app.documents.operatorhub_source import OperatorHubSourceError
from app.documents.review_pdf import REVIEW_PDF_TYPES
from app.documents.schemas import (
    ActiveFilter,
    ClassificationCreate,
    ClassificationListOut,
    ClassificationOut,
    ClassificationUpdate,
    ComplianceDashboardOut,
    ControlledDocumentArchive,
    ControlledDocumentConfirmMetadata,
    ControlledDocumentCreate,
    ControlledDocumentListOut,
    ControlledDocumentOut,
    ControlledDocumentRestore,
    ControlledDocumentUpdate,
    DepartmentCreate,
    DepartmentListOut,
    DepartmentOut,
    DepartmentUpdate,
    DocumentReviewActionCreate,
    DocumentReviewActionResolve,
    DocumentReviewApprove,
    DocumentReviewCreate,
    DocumentReviewFeedbackUpdate,
    DocumentReviewListOut,
    DocumentReviewOut,
    DocumentReviewReassign,
    DocumentReviewSignOff,
    DocumentReviewVersioned,
    DocumentStatusFilter,
    DocumentTypeListOut,
    EligibleReviewerListOut,
    ImportApprovalCreateIn,
    ImportApprovalOut,
    ImportExecuteIn,
    ImportPreviewOut,
    ImportRunDetailOut,
    ImportRunListOut,
    ImportUploadIn,
    OperatorHubApprovalCreateIn,
    OperatorHubExecuteIn,
    OperatorHubPreviewIn,
    OperatorHubPreviewOut,
    OperatorHubRosterApprovalCreateIn,
    OperatorHubRosterExecuteIn,
    OperatorHubRosterPreviewIn,
    OperatorHubRosterPreviewOut,
    AssignmentNotifyRecipientOut,
    AssignmentPreviewIn,
    AssignmentPreviewOut,
    ConfirmAssignmentsNotifyIn,
    ConfirmAssignmentsNotifyOut,
    ConfirmReviewAssignmentsIn,
    ConfirmReviewAssignmentsOut,
    GenerateMissingEmailsApplyIn,
    GenerateMissingEmailsApplyOut,
    GenerateMissingEmailsPreviewOut,
    ReviewPacketTemplateOut,
    ReviewPacketTemplatePreviewIn,
    ReviewPacketTemplateResetIn,
    ReviewPacketTemplateUpdate,
    ReviewComplianceFilter,
    ReviewEmployeeAssignmentUpdate,
    ReviewEmployeeCreate,
    ReviewEmployeeListOut,
    ReviewEmployeeOut,
    ReviewEmployeeUpdate,
    VerifyEmployeeEmailIn,
    ReviewGroupAssignIn,
    ReviewGroupCreate,
    ReviewGroupDetailOut,
    ReviewGroupListOut,
    ReviewGroupMemberAdd,
    ReviewGroupMemberOut,
    ReviewGroupOut,
    ReviewGroupUpdate,
    ReviewRoundAssignees,
    ReviewRoundCreate,
    ReviewRoundFollowUp,
    ReviewPlanActivateIn,
    ReviewPlanBoardOut,
    ReviewPlanCreate,
    ReviewPlanListOut,
    ReviewPlanOut,
    ReviewPlanUpdate,
    ReviewRoundSopCopyOut,
    ReviewRoundSopUploadIn,
    ReviewTrackerOut,
    SetupOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

Viewer = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_VIEW))]
Creator = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_CREATE))]
Editor = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_EDIT))]
Archiver = Annotated[
    UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_ARCHIVE))
]
ReviewManager = Annotated[
    UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_MANAGE_REVIEWS))
]
Reviewer = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_REVIEW))]
Approver = Annotated[
    UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_APPROVE))
]
Admin = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_ADMIN))]
Exporter = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_EXPORT))]
Importer = Annotated[UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_IMPORT))]
RosterManager = Annotated[
    UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_MANAGE_ROSTER))
]
GroupManager = Annotated[
    UserPrincipal, Depends(require_permission(Permission.DOCUMENT_CONTROL_MANAGE_GROUPS))
]
RosterImporter = Annotated[
    UserPrincipal,
    Depends(
        require_all_permissions(
            Permission.DOCUMENT_CONTROL_MANAGE_ROSTER,
            Permission.DOCUMENT_CONTROL_MANAGE_GROUPS,
        )
    ),
]


def _database_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "error": "database_unavailable",
            "message": "Document Control is unavailable because the database could not be reached.",
        },
    )


def _error(status_code: int, error: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"error": error, "message": message, **extra}
    )


def _write_error(error: Exception) -> HTTPException:
    if isinstance(error, service.DepartmentNotFoundError):
        return _error(status.HTTP_404_NOT_FOUND, "department_not_found", "No such department.")
    if isinstance(error, roster_service.EmployeeNotFoundError):
        return _error(status.HTTP_404_NOT_FOUND, "employee_not_found", "No such roster employee.")
    if isinstance(error, roster_service.GroupNotFoundError):
        return _error(status.HTTP_404_NOT_FOUND, "group_not_found", "No such review group.")
    if isinstance(error, roster_service.MemberNotFoundError):
        return _error(
            status.HTTP_404_NOT_FOUND,
            "member_not_found",
            "No such group membership.",
        )
    if isinstance(error, assignment_service.AssignmentNotFoundError):
        return _error(
            status.HTTP_404_NOT_FOUND,
            "assignment_not_found",
            "No such review assignment.",
        )
    if isinstance(error, assignment_service.RoundNotFoundError):
        return _error(
            status.HTTP_404_NOT_FOUND,
            "round_not_found",
            "No such review round.",
        )
    if isinstance(error, classification_service.ClassificationNotFoundError):
        return _error(
            status.HTTP_404_NOT_FOUND,
            "classification_not_found",
            "No such classification.",
        )
    if isinstance(error, packet_template_service.PacketTemplateNotFoundError):
        return _error(
            status.HTTP_404_NOT_FOUND,
            "packet_template_not_found",
            "Review packet template was not found.",
        )
    if isinstance(error, register_service.DocumentNotFoundError):
        return _error(status.HTTP_404_NOT_FOUND, "document_not_found", "No such document.")
    if isinstance(error, review_service.ReviewNotFoundError):
        return _error(status.HTTP_404_NOT_FOUND, "review_not_found", "No such review.")
    if isinstance(error, review_plan_service.ReviewPlanNotFoundError):
        return _error(status.HTTP_404_NOT_FOUND, "review_plan_not_found", "No such review plan.")
    if isinstance(error, register_service.DocumentConflictError):
        return _error(
            status.HTTP_409_CONFLICT,
            "edit_conflict",
            "The document changed since it was loaded; nothing was saved.",
            current=error.current.model_dump(by_alias=True, mode="json"),
        )
    if isinstance(error, review_service.ReviewConflictError):
        return _error(
            status.HTTP_409_CONFLICT,
            "edit_conflict",
            "The review changed since it was loaded; nothing was saved.",
            current=error.current.model_dump(by_alias=True, mode="json"),
        )
    if isinstance(
        error,
        (
            service.DepartmentRuleError,
            classification_service.ClassificationRuleError,
            register_service.DocumentRuleError,
            review_service.ReviewRuleError,
            roster_service.RosterRuleError,
            assignment_service.AssignmentRuleError,
            packet_template_service.PacketTemplateRuleError,
            packet_evidence_service.PacketEvidenceError,
            review_plan_service.ReviewPlanError,
            assignment_selection.SelectionRuleError,
        ),
    ):
        return _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            error.error,
            error.message,
            field=error.field,
        )
    return _database_unavailable()


def get_db() -> Iterator[Session]:
    try:
        sessionmaker = get_sessionmaker()
    except DatabaseNotConfiguredError:
        raise _database_unavailable() from None
    db = sessionmaker()
    try:
        yield db
    finally:
        db.close()


def review_export_sessions() -> Callable[[], AbstractContextManager[Session]]:
    """Session factory for review-PDF audit writes (overridable in tests)."""
    try:
        return get_sessionmaker()
    except DatabaseNotConfiguredError:
        raise _database_unavailable() from None


Db = Annotated[Session, Depends(get_db)]
ReviewExportSessions = Annotated[
    Callable[[], AbstractContextManager[Session]], Depends(review_export_sessions)
]


def _actor(principal: UserPrincipal) -> service.Actor:
    return service.Actor(principal.actor_id, dt.datetime.now(dt.UTC))


def _commit[T](db: Session, result: T) -> T:
    db.commit()
    return result


@router.get("/setup", response_model=SetupOut)
def get_setup(_viewer: Viewer, db: Db) -> SetupOut:
    return service.setup_status(db)


@router.get("/dashboard", response_model=ComplianceDashboardOut)
def get_compliance_dashboard(
    _viewer: Viewer,
    db: Db,
    q: Annotated[str | None, Query(max_length=200)] = None,
    department_id: Annotated[int | None, Query(alias="departmentId", ge=1)] = None,
    classification_id: Annotated[int | None, Query(alias="classificationId", ge=1)] = None,
    document_type: Annotated[str | None, Query(alias="documentType")] = None,
    review_status: Annotated[ReviewComplianceFilter, Query(alias="reviewStatus")] = "all",
    awaiting_approval: Annotated[bool, Query(alias="awaitingApproval")] = False,
    awaiting_assignment: Annotated[bool, Query(alias="awaitingAssignment")] = False,
    assigned_reviewer_user_id: Annotated[
        str | None, Query(alias="assignedReviewerUserId", max_length=64)
    ] = None,
    due_month: Annotated[str | None, Query(alias="dueMonth", max_length=7)] = None,
    completed_month: Annotated[str | None, Query(alias="completedMonth", max_length=7)] = None,
    department_scope: Annotated[str | None, Query(alias="departmentScope")] = None,
) -> ComplianceDashboardOut:
    """Active-document compliance KPIs, charts, and actionable review list."""
    from app.documents.department_scope import parse_department_scope

    try:
        scope = parse_department_scope(department_scope)
    except ValueError:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "department_scope_invalid",
            "departmentScope must be all, production, or departments.",
            field="departmentScope",
        ) from None
    return dashboard_service.build_compliance_dashboard(
        db,
        q=q,
        department_id=department_id,
        classification_id=classification_id,
        document_type=document_type,
        review_compliance_filter=review_status,  # type: ignore[arg-type]
        awaiting_approval=awaiting_approval,
        awaiting_assignment=awaiting_assignment,
        assigned_reviewer_user_id=assigned_reviewer_user_id,
        due_month=due_month,
        completed_month=completed_month,
        department_scope=scope,
    )


@router.get("/document-types", response_model=DocumentTypeListOut)
def get_document_types(_viewer: Viewer) -> DocumentTypeListOut:
    return service.list_document_types()


@router.get("/departments/reference", response_model=DepartmentListOut)
def get_department_reference(_viewer: Viewer, db: Db) -> DepartmentListOut:
    """Active departments for document forms (read-only)."""
    return service.list_department_reference(db)


@router.get("/departments", response_model=DepartmentListOut)
def list_departments(
    viewer: Viewer,
    db: Db,
    include_inactive: Annotated[bool, Query()] = False,
    active: Annotated[ActiveFilter | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> DepartmentListOut:
    """Department catalog.

    Active-only by default for forms. Administration may pass ``include_inactive``,
    ``active``, and ``q``; listing inactive departments requires admin.
    """
    wants_inactive = include_inactive or active in {"all", "inactive"}
    if wants_inactive and not viewer.has(Permission.DOCUMENT_CONTROL_ADMIN):
        raise _error(
            status.HTTP_403_FORBIDDEN,
            "permission_denied",
            "Listing inactive departments requires Document Control administration.",
        )
    return service.list_departments(db, include_inactive=include_inactive, active=active, q=q)


@router.post(
    "/departments",
    response_model=DepartmentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_department(admin: Admin, db: Db, body: DepartmentCreate) -> DepartmentOut:
    try:
        return _commit(db, service.create_department(db, body, _actor(admin)))
    except (service.DepartmentRuleError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.patch("/departments/{department_id}", response_model=DepartmentOut)
def update_department(
    admin: Admin, db: Db, department_id: int, body: DepartmentUpdate
) -> DepartmentOut:
    try:
        return _commit(db, service.update_department(db, department_id, body, _actor(admin)))
    except (
        service.DepartmentNotFoundError,
        service.DepartmentRuleError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/departments/{department_id}/deactivate", response_model=DepartmentOut)
def deactivate_department(admin: Admin, db: Db, department_id: int) -> DepartmentOut:
    try:
        return _commit(db, service.deactivate_department(db, department_id, _actor(admin)))
    except (service.DepartmentNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/departments/{department_id}/reactivate", response_model=DepartmentOut)
def reactivate_department(admin: Admin, db: Db, department_id: int) -> DepartmentOut:
    try:
        return _commit(db, service.reactivate_department(db, department_id, _actor(admin)))
    except (service.DepartmentNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.get("/review-employees/reference", response_model=ReviewEmployeeListOut)
def get_review_employee_reference(
    _viewer: Annotated[
        UserPrincipal,
        Depends(
            require_any_permission(
                Permission.DOCUMENT_CONTROL_MANAGE_GROUPS,
                Permission.DOCUMENT_CONTROL_MANAGE_ROSTER,
                Permission.DOCUMENT_CONTROL_MANAGE_REVIEWS,
            )
        ),
    ],
    db: Db,
) -> ReviewEmployeeListOut:
    """Active roster employees for group membership pickers."""
    return roster_service.list_employees(db, active="active")


@router.get("/review-employees", response_model=ReviewEmployeeListOut)
def list_review_employees(
    _manager: RosterManager,
    db: Db,
    active: Annotated[ActiveFilter | None, Query()] = "all",
    q: Annotated[str | None, Query(max_length=200)] = None,
    source_system: Annotated[str | None, Query(alias="sourceSystem", max_length=32)] = None,
    shift: Annotated[str | None, Query(max_length=8)] = None,
    functional_area: Annotated[str | None, Query(alias="functionalArea", max_length=64)] = None,
) -> ReviewEmployeeListOut:
    return roster_service.list_employees(
        db,
        active=active,
        q=q,
        source_system=source_system,
        shift=shift,
        functional_area=functional_area,
    )


@router.get(
    "/admin/review-packet-templates/production",
    response_model=ReviewPacketTemplateOut,
)
def get_production_packet_template(
    _viewer: Annotated[
        UserPrincipal,
        Depends(
            require_any_permission(
                Permission.DOCUMENT_CONTROL_ADMIN,
                Permission.DOCUMENT_CONTROL_EXPORT,
                Permission.DOCUMENT_CONTROL_MANAGE_REVIEWS,
            )
        ),
    ],
    db: Db,
) -> ReviewPacketTemplateOut:
    """Load the approved Production review packet template settings (read)."""
    try:
        return packet_template_service.get_production_template(db)
    except packet_template_service.PacketTemplateNotFoundError as error:
        raise _write_error(error) from error


@router.put(
    "/admin/review-packet-templates/production",
    response_model=ReviewPacketTemplateOut,
)
def update_production_packet_template(
    admin: Admin, db: Db, body: ReviewPacketTemplateUpdate
) -> ReviewPacketTemplateOut:
    """Save Production review packet template settings."""
    try:
        return _commit(
            db,
            packet_template_service.update_production_template(db, body, _actor(admin)),
        )
    except (
        packet_template_service.PacketTemplateNotFoundError,
        packet_template_service.PacketTemplateRuleError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/admin/review-packet-templates/production/reset",
    response_model=ReviewPacketTemplateOut,
)
def reset_production_packet_template(
    admin: Admin, db: Db, body: ReviewPacketTemplateResetIn
) -> ReviewPacketTemplateOut:
    """Reset saved Production template settings to built-in defaults."""
    try:
        return _commit(
            db,
            packet_template_service.reset_production_template_to_defaults(
                db, confirm=body.confirm, actor=_actor(admin)
            ),
        )
    except (
        packet_template_service.PacketTemplateNotFoundError,
        packet_template_service.PacketTemplateRuleError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/admin/review-packet-templates/production/preview",
    responses={
        200: {"content": {"application/pdf": {}}},
        403: {"description": "Missing documentControl.admin"},
    },
)
def preview_production_packet_template(
    admin: Admin,
    db: Db,
    body: ReviewPacketTemplatePreviewIn,
    disposition: Annotated[str, Query()] = "inline",
) -> Response:
    """Generate a SAMPLE template PDF. Does not create reviews or assignments."""
    del admin
    disp = disposition.strip().lower()
    if disp not in {"attachment", "inline"}:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_disposition",
            "Disposition must be attachment or inline.",
        )
    try:
        if body.draft is not None:
            settings = packet_template_service.settings_from_update(body.draft)
        else:
            settings = packet_template_service.load_production_settings(db)
        result = packet_template_service.render_template_preview_pdf(
            settings=settings,
            extra_feedback_pages=body.extra_feedback_pages,
        )
    except packet_template_service.PacketTemplateRuleError as error:
        raise _write_error(error) from error
    return Response(
        content=result.body,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disp}; filename="{result.filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/review-employees/actions/generate-missing-emails/preview",
    response_model=GenerateMissingEmailsPreviewOut,
)
def preview_generate_missing_emails(
    _manager: RosterManager, db: Db
) -> GenerateMissingEmailsPreviewOut:
    """Preview LCY-convention emails for roster rows without an address. Read-only."""
    return roster_service.preview_generate_missing_emails(db)


@router.post(
    "/review-employees/actions/generate-missing-emails/apply",
    response_model=GenerateMissingEmailsApplyOut,
)
def apply_generate_missing_emails(
    manager: RosterManager, db: Db, body: GenerateMissingEmailsApplyIn
) -> GenerateMissingEmailsApplyOut:
    """Apply approved generated emails. Never overwrites existing addresses. Does not notify."""
    try:
        return _commit(
            db, roster_service.apply_generated_emails(db, body, _actor(manager))
        )
    except (roster_service.RosterRuleError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.get("/review-employees/{employee_id}", response_model=ReviewEmployeeOut)
def get_review_employee(_manager: RosterManager, db: Db, employee_id: int) -> ReviewEmployeeOut:
    try:
        return roster_service.get_employee(db, employee_id)
    except roster_service.EmployeeNotFoundError as error:
        raise _write_error(error) from error


@router.post(
    "/review-employees",
    response_model=ReviewEmployeeOut,
    status_code=status.HTTP_201_CREATED,
)
def create_review_employee(
    manager: RosterManager, db: Db, body: ReviewEmployeeCreate
) -> ReviewEmployeeOut:
    try:
        return _commit(db, roster_service.create_employee(db, body, _actor(manager)))
    except (roster_service.RosterRuleError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.patch("/review-employees/{employee_id}", response_model=ReviewEmployeeOut)
def update_review_employee(
    manager: RosterManager, db: Db, employee_id: int, body: ReviewEmployeeUpdate
) -> ReviewEmployeeOut:
    try:
        return _commit(db, roster_service.update_employee(db, employee_id, body, _actor(manager)))
    except (
        roster_service.EmployeeNotFoundError,
        roster_service.RosterRuleError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/review-employees/{employee_id}/deactivate", response_model=ReviewEmployeeOut)
def deactivate_review_employee(
    manager: RosterManager, db: Db, employee_id: int
) -> ReviewEmployeeOut:
    try:
        return _commit(db, roster_service.deactivate_employee(db, employee_id, _actor(manager)))
    except (roster_service.EmployeeNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/review-employees/{employee_id}/reactivate", response_model=ReviewEmployeeOut)
def reactivate_review_employee(
    manager: RosterManager, db: Db, employee_id: int
) -> ReviewEmployeeOut:
    try:
        return _commit(db, roster_service.reactivate_employee(db, employee_id, _actor(manager)))
    except (roster_service.EmployeeNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/review-employees/{employee_id}/verify-email",
    response_model=ReviewEmployeeOut,
)
def verify_review_employee_email(
    manager: RosterManager, db: Db, employee_id: int, body: VerifyEmployeeEmailIn
) -> ReviewEmployeeOut:
    """Mark a roster email verified after administrator confirmation. Does not send mail."""
    try:
        return _commit(
            db,
            roster_service.verify_employee_email(
                db, employee_id, confirm=body.confirm, actor=_actor(manager)
            ),
        )
    except (
        roster_service.EmployeeNotFoundError,
        roster_service.RosterRuleError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.get("/review-groups/reference", response_model=ReviewGroupListOut)
def get_review_group_reference(
    _viewer: Annotated[
        UserPrincipal,
        Depends(
            require_any_permission(
                Permission.DOCUMENT_CONTROL_MANAGE_REVIEWS,
                Permission.DOCUMENT_CONTROL_MANAGE_GROUPS,
            )
        ),
    ],
    db: Db,
) -> ReviewGroupListOut:
    """Active assignment groups for review scheduling pickers."""
    return roster_service.list_groups(db, active="active")


@router.get("/review-groups", response_model=ReviewGroupListOut)
def list_review_groups(
    _manager: GroupManager,
    db: Db,
    active: Annotated[ActiveFilter | None, Query()] = "all",
    q: Annotated[str | None, Query(max_length=200)] = None,
    shift: Annotated[str | None, Query(max_length=8)] = None,
    function: Annotated[str | None, Query(max_length=32)] = None,
) -> ReviewGroupListOut:
    return roster_service.list_groups(db, active=active, q=q, shift=shift, function=function)


@router.get("/review-groups/{group_id}", response_model=ReviewGroupDetailOut)
def get_review_group(
    _manager: GroupManager,
    db: Db,
    group_id: int,
    include_inactive_members: Annotated[bool, Query(alias="includeInactiveMembers")] = False,
) -> ReviewGroupDetailOut:
    try:
        return roster_service.get_group(
            db, group_id, include_inactive_members=include_inactive_members
        )
    except roster_service.GroupNotFoundError as error:
        raise _write_error(error) from error


@router.post(
    "/review-groups",
    response_model=ReviewGroupOut,
    status_code=status.HTTP_201_CREATED,
)
def create_review_group(manager: GroupManager, db: Db, body: ReviewGroupCreate) -> ReviewGroupOut:
    try:
        return _commit(db, roster_service.create_group(db, body, _actor(manager)))
    except (roster_service.RosterRuleError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.patch("/review-groups/{group_id}", response_model=ReviewGroupOut)
def update_review_group(
    manager: GroupManager, db: Db, group_id: int, body: ReviewGroupUpdate
) -> ReviewGroupOut:
    try:
        return _commit(db, roster_service.update_group(db, group_id, body, _actor(manager)))
    except (
        roster_service.GroupNotFoundError,
        roster_service.RosterRuleError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/review-groups/{group_id}/deactivate", response_model=ReviewGroupOut)
def deactivate_review_group(manager: GroupManager, db: Db, group_id: int) -> ReviewGroupOut:
    try:
        return _commit(db, roster_service.deactivate_group(db, group_id, _actor(manager)))
    except (roster_service.GroupNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/review-groups/{group_id}/reactivate", response_model=ReviewGroupOut)
def reactivate_review_group(manager: GroupManager, db: Db, group_id: int) -> ReviewGroupOut:
    try:
        return _commit(db, roster_service.reactivate_group(db, group_id, _actor(manager)))
    except (roster_service.GroupNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/review-groups/{group_id}/members",
    response_model=ReviewGroupMemberOut,
    status_code=status.HTTP_201_CREATED,
)
def add_review_group_member(
    manager: GroupManager, db: Db, group_id: int, body: ReviewGroupMemberAdd
) -> ReviewGroupMemberOut:
    try:
        return _commit(db, roster_service.add_group_member(db, group_id, body, _actor(manager)))
    except (
        roster_service.GroupNotFoundError,
        roster_service.EmployeeNotFoundError,
        roster_service.RosterRuleError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/review-groups/{group_id}/members/{member_id}/remove",
    response_model=ReviewGroupMemberOut,
)
def remove_review_group_member(
    manager: GroupManager, db: Db, group_id: int, member_id: int
) -> ReviewGroupMemberOut:
    try:
        return _commit(
            db, roster_service.remove_group_member(db, group_id, member_id, _actor(manager))
        )
    except (
        roster_service.MemberNotFoundError,
        roster_service.EmployeeNotFoundError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.get("/classifications/reference", response_model=ClassificationListOut)
def get_classification_reference(_viewer: Viewer, db: Db) -> ClassificationListOut:
    return classification_service.list_classification_reference(db)


@router.get("/classifications", response_model=ClassificationListOut)
def list_classifications(
    viewer: Viewer,
    db: Db,
    include_inactive: Annotated[bool, Query()] = False,
    active: Annotated[ActiveFilter | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> ClassificationListOut:
    wants_inactive = include_inactive or active in {"all", "inactive"}
    if wants_inactive and not viewer.has(Permission.DOCUMENT_CONTROL_ADMIN):
        raise _error(
            status.HTTP_403_FORBIDDEN,
            "permission_denied",
            "Listing inactive classifications requires Document Control administration.",
        )
    return classification_service.list_classifications(
        db, include_inactive=include_inactive, active=active, q=q
    )


@router.post(
    "/classifications",
    response_model=ClassificationOut,
    status_code=status.HTTP_201_CREATED,
)
def create_classification(admin: Admin, db: Db, body: ClassificationCreate) -> ClassificationOut:
    try:
        return _commit(db, classification_service.create_classification(db, body, _actor(admin)))
    except (classification_service.ClassificationRuleError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.patch("/classifications/{classification_id}", response_model=ClassificationOut)
def update_classification(
    admin: Admin, db: Db, classification_id: int, body: ClassificationUpdate
) -> ClassificationOut:
    try:
        return _commit(
            db,
            classification_service.update_classification(
                db, classification_id, body, _actor(admin)
            ),
        )
    except (
        classification_service.ClassificationNotFoundError,
        classification_service.ClassificationRuleError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/classifications/{classification_id}/deactivate", response_model=ClassificationOut)
def deactivate_classification(admin: Admin, db: Db, classification_id: int) -> ClassificationOut:
    try:
        return _commit(
            db,
            classification_service.deactivate_classification(db, classification_id, _actor(admin)),
        )
    except (classification_service.ClassificationNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/classifications/{classification_id}/reactivate", response_model=ClassificationOut)
def reactivate_classification(admin: Admin, db: Db, classification_id: int) -> ClassificationOut:
    try:
        return _commit(
            db,
            classification_service.reactivate_classification(db, classification_id, _actor(admin)),
        )
    except (classification_service.ClassificationNotFoundError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.get("/controlled-documents", response_model=ControlledDocumentListOut)
def list_controlled_documents(
    _viewer: Viewer,
    db: Db,
    q: Annotated[str | None, Query(max_length=200)] = None,
    department_id: Annotated[int | None, Query(ge=1)] = None,
    department_scope: Annotated[str | None, Query(alias="departmentScope")] = None,
    document_type: Annotated[str | None, Query(max_length=50)] = None,
    classification_id: Annotated[int | None, Query(ge=1)] = None,
    review_status: Annotated[ReviewComplianceFilter, Query()] = "all",
    status_filter: Annotated[DocumentStatusFilter, Query(alias="status")] = "active",
) -> ControlledDocumentListOut:
    from app.documents.department_scope import parse_department_scope

    try:
        scope = parse_department_scope(department_scope)
    except ValueError:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "department_scope_invalid",
            "departmentScope must be all, production, or departments.",
            field="departmentScope",
        ) from None
    return register_service.list_controlled_documents(
        db,
        q=q,
        department_id=department_id,
        department_scope=scope,
        document_type=document_type,
        classification_id=classification_id,
        review_compliance_filter=review_status,
        status=status_filter,
    )


@router.get("/controlled-documents/{document_id}", response_model=ControlledDocumentOut)
def get_controlled_document(_viewer: Viewer, db: Db, document_id: int) -> ControlledDocumentOut:
    try:
        return register_service.get_controlled_document(db, document_id)
    except register_service.DocumentNotFoundError as error:
        raise _write_error(error) from error


@router.post(
    "/controlled-documents",
    response_model=ControlledDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_controlled_document(
    creator: Creator, db: Db, body: ControlledDocumentCreate
) -> ControlledDocumentOut:
    try:
        return _commit(db, register_service.create_controlled_document(db, body, _actor(creator)))
    except (register_service.DocumentRuleError, SQLAlchemyError) as error:
        db.rollback()
        raise _write_error(error) from error


@router.patch(
    "/controlled-documents/{document_id}",
    response_model=ControlledDocumentOut,
)
def update_controlled_document(
    editor: Editor, db: Db, document_id: int, body: ControlledDocumentUpdate
) -> ControlledDocumentOut:
    try:
        return _commit(
            db,
            register_service.update_controlled_document(db, document_id, body, _actor(editor)),
        )
    except (
        register_service.DocumentNotFoundError,
        register_service.DocumentRuleError,
        register_service.DocumentConflictError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/controlled-documents/{document_id}/confirm-metadata",
    response_model=ControlledDocumentOut,
)
def confirm_controlled_document_metadata(
    editor: Editor, db: Db, document_id: int, body: ControlledDocumentConfirmMetadata
) -> ControlledDocumentOut:
    try:
        return _commit(
            db,
            register_service.confirm_document_metadata(
                db, document_id, body, _actor(editor)
            ),
        )
    except (
        register_service.DocumentNotFoundError,
        register_service.DocumentRuleError,
        register_service.DocumentConflictError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/controlled-documents/{document_id}/archive",
    response_model=ControlledDocumentOut,
)
def archive_controlled_document(
    archiver: Archiver, db: Db, document_id: int, body: ControlledDocumentArchive
) -> ControlledDocumentOut:
    try:
        return _commit(
            db,
            register_service.archive_controlled_document(db, document_id, body, _actor(archiver)),
        )
    except (
        register_service.DocumentNotFoundError,
        register_service.DocumentRuleError,
        register_service.DocumentConflictError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/controlled-documents/{document_id}/restore",
    response_model=ControlledDocumentOut,
)
def restore_controlled_document(
    archiver: Archiver, db: Db, document_id: int, body: ControlledDocumentRestore
) -> ControlledDocumentOut:
    try:
        return _commit(
            db,
            register_service.restore_controlled_document(db, document_id, body, _actor(archiver)),
        )
    except (
        register_service.DocumentNotFoundError,
        register_service.DocumentRuleError,
        register_service.DocumentConflictError,
        SQLAlchemyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


def _review_write_errors() -> tuple[type[BaseException], ...]:
    return (
        register_service.DocumentNotFoundError,
        review_service.ReviewNotFoundError,
        review_service.ReviewRuleError,
        review_service.ReviewConflictError,
        SQLAlchemyError,
    )


@router.get("/reviews/tracker", response_model=ReviewTrackerOut)
def get_review_tracker(
    _viewer: Viewer,
    db: Db,
    department_scope: Annotated[str | None, Query(alias="departmentScope")] = None,
) -> ReviewTrackerOut:
    from app.documents.department_scope import parse_department_scope

    try:
        scope = parse_department_scope(department_scope)
    except ValueError:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "department_scope_invalid",
            "departmentScope must be all, production, or departments.",
            field="departmentScope",
        ) from None
    return review_service.list_tracker(db, department_scope=scope)


@router.get("/reviews/history", response_model=DocumentReviewListOut)
def get_review_history(
    _viewer: Viewer,
    db: Db,
    department_scope: Annotated[str | None, Query(alias="departmentScope")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> DocumentReviewListOut:
    from app.documents.department_scope import parse_department_scope

    try:
        scope = parse_department_scope(department_scope)
    except ValueError:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "department_scope_invalid",
            "departmentScope must be all, production, or departments.",
            field="departmentScope",
        ) from None
    return review_service.list_review_history(db, department_scope=scope, limit=limit)


@router.get("/reviewers", response_model=EligibleReviewerListOut)
def list_eligible_reviewers(
    _viewer: Viewer,
    db: Db,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> EligibleReviewerListOut:
    """Active users with effective ``documentControl.review`` permission."""
    return review_service.list_eligible_reviewers(db, q=q)


@router.get("/review-plans/board", response_model=ReviewPlanBoardOut)
def get_review_plan_board(
    _viewer: Viewer,
    db: Db,
    filter: Annotated[str, Query()] = "all",
) -> ReviewPlanBoardOut:
    """Production SOP planned-review queue (documents + plans + open reviews)."""
    allowed = {
        "all",
        "due_14",
        "due_30",
        "overdue",
        "unplanned",
        "draft",
        "ready",
        "active_reviews",
    }
    board_filter = filter.strip().lower()
    if board_filter not in allowed:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_filter",
            "Unknown planning board filter.",
            field="filter",
        )
    return review_plan_service.planning_board(db, board_filter=board_filter)


@router.get("/review-plans", response_model=ReviewPlanListOut)
def list_review_plans(
    _viewer: Viewer,
    db: Db,
    status: Annotated[str | None, Query()] = None,
) -> ReviewPlanListOut:
    return review_plan_service.list_plans(db, status=status)


@router.post(
    "/review-plans",
    response_model=ReviewPlanOut,
    status_code=status.HTTP_201_CREATED,
)
def create_review_plan(
    manager: ReviewManager, db: Db, body: ReviewPlanCreate
) -> ReviewPlanOut:
    try:
        return _commit(db, review_plan_service.create_plan(db, body, _actor(manager)))
    except (
        review_plan_service.ReviewPlanError,
        review_service.ReviewRuleError,
        assignment_selection.SelectionRuleError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.get("/review-plans/{plan_id}", response_model=ReviewPlanOut)
def get_review_plan(_viewer: Viewer, db: Db, plan_id: int) -> ReviewPlanOut:
    try:
        return review_plan_service.get_plan(db, plan_id)
    except review_plan_service.ReviewPlanNotFoundError as error:
        raise _write_error(error) from error


@router.patch("/review-plans/{plan_id}", response_model=ReviewPlanOut)
def update_review_plan(
    manager: ReviewManager, db: Db, plan_id: int, body: ReviewPlanUpdate
) -> ReviewPlanOut:
    try:
        return _commit(db, review_plan_service.update_plan(db, plan_id, body, _actor(manager)))
    except (
        review_plan_service.ReviewPlanNotFoundError,
        review_plan_service.ReviewPlanError,
        review_service.ReviewRuleError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/review-plans/{plan_id}/cancel", response_model=ReviewPlanOut)
def cancel_review_plan(
    manager: ReviewManager, db: Db, plan_id: int
) -> ReviewPlanOut:
    try:
        return _commit(db, review_plan_service.cancel_plan(db, plan_id, _actor(manager)))
    except (
        review_plan_service.ReviewPlanNotFoundError,
        review_plan_service.ReviewPlanError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/review-plans/{plan_id}/activate", response_model=DocumentReviewOut)
def activate_review_plan(
    manager: ReviewManager, db: Db, plan_id: int, body: ReviewPlanActivateIn
) -> DocumentReviewOut:
    """Atomic Start Review: formal review + Round 1 snapshots + optional notify."""
    try:
        return _commit(
            db, review_plan_service.activate_plan(db, plan_id, body, _actor(manager))
        )
    except (
        review_plan_service.ReviewPlanNotFoundError,
        review_plan_service.ReviewPlanError,
        review_service.ReviewRuleError,
        assignment_selection.SelectionRuleError,
        assignment_service.AssignmentRuleError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.get(
    "/review-plans/{plan_id}/pdf",
    responses={
        200: {"content": {"application/pdf": {}}},
        404: {"description": "No such plan"},
        422: {"description": "Preview unavailable"},
    },
)
def download_review_plan_pdf(
    exporter: Exporter,
    db: Db,
    plan_id: int,
    extra_feedback_pages: Annotated[
        int, Query(alias="extraFeedbackPages", ge=0, le=10)
    ] = 0,
    disposition: Annotated[str, Query()] = "inline",
) -> Response:
    """Planning packet preview (watermarked). Does not create a review or queue email."""
    ensure(exporter, Permission.DOCUMENT_CONTROL_VIEW, Permission.DOCUMENT_CONTROL_EXPORT)
    disp = disposition.strip().lower()
    if disp not in {"attachment", "inline"}:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_disposition",
            "Disposition must be attachment or inline.",
        )
    try:
        body, filename = review_plan_service.render_planning_packet(
            db,
            plan_id,
            extra_feedback_pages=extra_feedback_pages,
        )
    except review_plan_service.ReviewPlanNotFoundError as error:
        raise _write_error(error) from error
    except review_plan_service.ReviewPlanError as error:
        raise _write_error(error) from error
    return Response(
        content=body,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disp}; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/controlled-documents/{document_id}/reviews",
    response_model=DocumentReviewListOut,
)
def list_document_reviews(_viewer: Viewer, db: Db, document_id: int) -> DocumentReviewListOut:
    try:
        return review_service.list_document_reviews(db, document_id)
    except register_service.DocumentNotFoundError as error:
        raise _write_error(error) from error


@router.post(
    "/controlled-documents/{document_id}/reviews",
    response_model=DocumentReviewOut,
    status_code=status.HTTP_201_CREATED,
)
def create_document_review(
    manager: ReviewManager, db: Db, document_id: int, body: DocumentReviewCreate
) -> DocumentReviewOut:
    try:
        return _commit(db, review_service.create_review(db, document_id, body, _actor(manager)))
    except _review_write_errors() as error:
        db.rollback()
        raise _write_error(error) from error


@router.get("/reviews/{review_id}", response_model=DocumentReviewOut)
def get_document_review(_viewer: Viewer, db: Db, review_id: int) -> DocumentReviewOut:
    try:
        return review_service.get_review(db, review_id)
    except review_service.ReviewNotFoundError as error:
        raise _write_error(error) from error


@router.get(
    "/reviews/{review_id}/pdf",
    responses={
        200: {"content": {"application/pdf": {}}},
        403: {"description": "Missing documentControl.export"},
        404: {"description": "No such review"},
        422: {"description": "Invalid export type"},
    },
)
def download_review_pdf(
    exporter: Exporter,
    db: Db,
    sessions: ReviewExportSessions,
    review_id: int,
    type: Annotated[str, Query(alias="type")] = "review-sheet",
    round_id: Annotated[int | None, Query(alias="roundId")] = None,
    extra_feedback_pages: Annotated[
        int, Query(alias="extraFeedbackPages", ge=0, le=10)
    ] = 0,
    disposition: Annotated[str, Query()] = "attachment",
) -> Response:
    """Review sheet, change form, Production forms, or complete packet (forms + SOP).

    ``roundId`` selects the employee review round printed in the packet.
    ``production-forms`` uses the round assignment snapshot for signature lines.
    ``complete-packet`` merges those forms with the retained SOP PDF for the round.
    ``extraFeedbackPages`` adds blank handwritten feedback pages (0–10).
    ``disposition=inline`` supports browser preview; default is download.
    The response is generated on demand and is not stored. SharePoint is not modified.
    """
    ensure(exporter, Permission.DOCUMENT_CONTROL_VIEW, Permission.DOCUMENT_CONTROL_EXPORT)
    pdf_type = type.strip().lower()
    if pdf_type not in REVIEW_PDF_TYPES:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_pdf_type",
            "Export type must be review-sheet, change-form, packet, "
            "production-forms, or complete-packet.",
        )
    disp = disposition.strip().lower()
    if disp not in {"attachment", "inline"}:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_disposition",
            "Disposition must be attachment or inline.",
        )
    try:
        # Render first; audit in a dedicated session so a failed audit cannot imply success.
        result = review_export.render_review_pdf_export(
            db,
            review_id,
            pdf_type,
            exporter,  # type: ignore[arg-type]
            round_id=round_id,
            extra_feedback_pages=extra_feedback_pages,
        )
        with sessions() as audit_db:
            review_export.audit_review_pdf_export(
                audit_db,
                review_id=review_id,
                pdf_type=pdf_type,  # type: ignore[arg-type]
                principal=exporter,
                result=result,
                round_id=round_id,
                extra_feedback_pages=extra_feedback_pages,
            )
            audit_db.commit()
        logger.info(
            "event=report_export result=ok report=document-review-%s format=pdf user=%s review=%s",
            pdf_type,
            exporter.user_id,
            review_id,
        )
    except review_service.ReviewNotFoundError as error:
        raise _write_error(error) from error
    except assignment_service.RoundNotFoundError as error:
        raise _write_error(error) from error
    except review_export.ProductionFormsRoundRequiredError as error:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            error.error,
            error.message,
        ) from error
    except packet_evidence_service.PacketEvidenceError as error:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            error.error,
            error.message,
            field=error.field,
        ) from error
    except SQLAlchemyError:
        logger.exception("event=report_export result=error report=document-review-%s", pdf_type)
        raise _database_unavailable() from None
    return Response(
        content=result.body,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disp}; filename="{result.filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/reviews/{review_id}/rounds/{round_id}/sop-copy",
    response_model=ReviewRoundSopCopyOut,
)
def get_review_round_sop_copy(
    _viewer: Viewer, db: Db, review_id: int, round_id: int
) -> ReviewRoundSopCopyOut:
    """Return retained SOP copy metadata for a review round (view permission)."""
    try:
        row = packet_evidence_service.get_sop_copy(db, round_id=round_id)
        if row is None or row.review_id != review_id:
            raise packet_evidence_service.PacketEvidenceError(
                "sop_not_found",
                "No SOP copy has been uploaded for this review round.",
            )
        return packet_evidence_service.sop_copy_out(row)
    except packet_evidence_service.PacketEvidenceError as error:
        if error.error == "sop_not_found":
            raise _error(
                status.HTTP_404_NOT_FOUND, error.error, error.message, field=error.field
            ) from error
        raise _write_error(error) from error


@router.post(
    "/reviews/{review_id}/rounds/{round_id}/sop-copy",
    response_model=ReviewRoundSopCopyOut,
    status_code=status.HTTP_201_CREATED,
)
def upload_review_round_sop_copy(
    manager: ReviewManager,
    db: Db,
    review_id: int,
    round_id: int,
    body: ReviewRoundSopUploadIn,
) -> ReviewRoundSopCopyOut:
    """Upload a current SOP PDF/DOCX for complete-packet assembly (manageReviews)."""
    try:
        content = base64.b64decode(body.file_base64, validate=True)
    except Exception as error:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_file_encoding",
            "The uploaded file could not be decoded.",
            field="fileBase64",
        ) from error
    try:
        result = packet_evidence_service.upload_sop_copy(
            db,
            review_id=review_id,
            round_id=round_id,
            filename=body.file_name,
            content=content,
            confirmed_current_copy=body.confirmed_current_copy,
            user_confirmed_revision=body.user_confirmed_revision,
            actor=_actor(manager),
        )
        db.commit()
        if result.status != "ready" or not result.complete_packet_ready:
            raise _error(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "docx_conversion_failed",
                result.error_message
                or "The SOP copy was stored but could not be prepared for the complete packet.",
                field="file",
            )
        return result
    except packet_evidence_service.PacketEvidenceError as error:
        db.rollback()
        if error.error == "round_not_found":
            raise _error(
                status.HTTP_404_NOT_FOUND, error.error, error.message, field=error.field
            ) from error
        raise _write_error(error) from error
    except SQLAlchemyError:
        db.rollback()
        logger.exception("event=sop_upload result=error review=%s round=%s", review_id, round_id)
        raise _database_unavailable() from None


@router.post("/reviews/{review_id}/start", response_model=DocumentReviewOut)
def start_document_review(
    reviewer: Reviewer, db: Db, review_id: int, body: DocumentReviewVersioned
) -> DocumentReviewOut:
    try:
        return _commit(db, review_service.start_review(db, review_id, body, _actor(reviewer)))
    except _review_write_errors() as error:
        db.rollback()
        raise _write_error(error) from error


@router.patch("/reviews/{review_id}/feedback", response_model=DocumentReviewOut)
def update_document_review_feedback(
    reviewer: Reviewer, db: Db, review_id: int, body: DocumentReviewFeedbackUpdate
) -> DocumentReviewOut:
    try:
        return _commit(db, review_service.update_feedback(db, review_id, body, _actor(reviewer)))
    except _review_write_errors() as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/reviews/{review_id}/actions", response_model=DocumentReviewOut)
def add_document_review_action(
    reviewer: Reviewer, db: Db, review_id: int, body: DocumentReviewActionCreate
) -> DocumentReviewOut:
    try:
        return _commit(db, review_service.add_action(db, review_id, body, _actor(reviewer)))
    except _review_write_errors() as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/reviews/{review_id}/actions/{action_id}/resolve",
    response_model=DocumentReviewOut,
)
def resolve_document_review_action(
    reviewer: Reviewer,
    db: Db,
    review_id: int,
    action_id: int,
    body: DocumentReviewActionResolve,
) -> DocumentReviewOut:
    try:
        return _commit(
            db,
            review_service.resolve_action(db, review_id, action_id, body, _actor(reviewer)),
        )
    except _review_write_errors() as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/reviews/{review_id}/prepare-signoff", response_model=DocumentReviewOut)
def prepare_document_review_signoff(
    reviewer: Reviewer, db: Db, review_id: int, body: DocumentReviewVersioned
) -> DocumentReviewOut:
    try:
        return _commit(db, review_service.prepare_signoff(db, review_id, body, _actor(reviewer)))
    except _review_write_errors() as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/reviews/{review_id}/sign-off", response_model=DocumentReviewOut)
def sign_off_document_review(
    reviewer: Reviewer, db: Db, review_id: int, body: DocumentReviewSignOff
) -> DocumentReviewOut:
    try:
        return _commit(db, review_service.sign_off(db, review_id, body, _actor(reviewer)))
    except _review_write_errors() as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/reviews/{review_id}/approve", response_model=DocumentReviewOut)
def approve_document_review(
    approver: Approver, db: Db, review_id: int, body: DocumentReviewApprove
) -> DocumentReviewOut:
    try:
        return _commit(db, review_service.approve(db, review_id, body, _actor(approver)))
    except _review_write_errors() as error:
        db.rollback()
        raise _write_error(error) from error


_XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _decode_upload(body: ImportUploadIn) -> tuple[bytes, import_preview.ImportPreviewOptions]:
    name = body.file_name.strip().lower()
    if not name.endswith(".xlsx") or name.endswith(".xlsm"):
        raise import_preview.ImportPreviewError("file_type", "Upload an .xlsx workbook.")
    try:
        content = base64.b64decode(body.file_base64, validate=True)
    except ValueError as error:
        raise import_preview.ImportPreviewError(
            "malformed_workbook",
            "The file could not be read as an Excel workbook.",
        ) from error
    options = import_preview.ImportPreviewOptions(
        column_mapping=body.column_mapping,
        department_overrides=body.department_overrides,
        classification_overrides=body.classification_overrides,
        row_resolutions=body.row_resolutions,
    )
    return content, options


def _preview_from_upload(db: Session, body: ImportUploadIn) -> import_preview.ImportPreviewOut:
    content, options = _decode_upload(body)
    departments, classifications, register = import_preview.load_catalog(db)
    return import_preview.preview_workbook(
        content,
        departments=departments,
        classifications=classifications,
        register=register,
        options=options,
    )


@router.post("/imports/preview", response_model=ImportPreviewOut)
def preview_document_import(_importer: Importer, db: Db, body: ImportUploadIn) -> ImportPreviewOut:
    """Parse a workbook for review. Does not create or update documents."""
    try:
        result = _preview_from_upload(db, body)
    except import_preview.ImportPreviewError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None
    db.rollback()
    return result


@router.post("/imports/preview/exceptions")
def download_import_exceptions(_importer: Importer, db: Db, body: ImportUploadIn) -> Response:
    """Download rows that need attention. The uploaded workbook is not stored."""
    try:
        preview = _preview_from_upload(db, body)
        payload = import_preview.render_exception_report(preview)
    except import_preview.ImportPreviewError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None
    db.rollback()
    return Response(
        content=payload,
        media_type=_XLSX_MEDIA,
        headers={"Content-Disposition": 'attachment; filename="document-import-exceptions.xlsx"'},
    )


@router.post("/imports/preview/review-export")
def download_import_review_export(_importer: Importer, db: Db, body: ImportUploadIn) -> Response:
    """Export reviewed mappings and exception decisions. Session-only; nothing is stored."""
    try:
        preview = _preview_from_upload(db, body)
        payload = import_preview.render_review_export(preview)
    except import_preview.ImportPreviewError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None
    db.rollback()
    return Response(
        content=payload,
        media_type=_XLSX_MEDIA,
        headers={
            "Content-Disposition": 'attachment; filename="document-import-review-decisions.xlsx"'
        },
    )


@router.post("/imports/approvals", response_model=ImportApprovalOut)
def create_document_import_approval(
    importer: Importer, db: Db, body: ImportApprovalCreateIn
) -> ImportApprovalOut:
    """Bind an approval to the exact workbook hash and resolution decisions."""
    try:
        content, options = _decode_upload(body)
        result = import_service.create_approval(
            db,
            body,
            content=content,
            options=options,
            actor=_actor(importer),
        )
        return _commit(db, result)
    except import_preview.ImportPreviewError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except import_service.ImportServiceError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None


@router.post("/imports/approvals/{approval_id}/execute", response_model=ImportRunDetailOut)
def execute_document_import(
    importer: Importer, db: Db, approval_id: uuid.UUID, body: ImportExecuteIn
) -> ImportRunDetailOut:
    """Revalidate the approved workbook and import approved rows transactionally."""
    if not body.confirm:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "confirmation_required",
            "Confirm that approved documents should be created or updated.",
        )
    try:
        content, options = _decode_upload(body)
        result = import_service.execute_import(
            db,
            approval_id,
            body,
            content=content,
            options=options,
            actor=_actor(importer),
        )
        return _commit(db, result)
    except import_preview.ImportPreviewError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except import_service.ImportServiceError as error:
        # Failed-run history may already be staged after the document savepoint rolled back.
        if error.error == "import_failed":
            try:
                db.commit()
            except SQLAlchemyError:
                logger.exception("document import failed-run history commit failed")
                db.rollback()
        else:
            db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        logger.exception("document import execute failed")
        db.rollback()
        raise _database_unavailable() from None


@router.get("/imports/runs", response_model=ImportRunListOut)
def list_document_import_runs(_importer: Importer, db: Db) -> ImportRunListOut:
    """Import history for Document Control administration."""
    try:
        return import_service.list_import_runs(db)
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None


@router.get("/imports/runs/{run_id}", response_model=ImportRunDetailOut)
def get_document_import_run(_importer: Importer, db: Db, run_id: uuid.UUID) -> ImportRunDetailOut:
    """Inspect one import run and its per-row outcomes."""
    try:
        return import_service.get_import_run(db, run_id)
    except import_service.ImportServiceError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None


def _operatorhub_rule_error(error: register_service.DocumentRuleError) -> HTTPException:
    """Map escaped DocumentRuleError to a structured 400 (no traceback to clients)."""
    return _error(
        status.HTTP_400_BAD_REQUEST,
        error.error,
        error.message,
        field=error.field,
    )


@router.post("/imports/operatorhub/preview", response_model=OperatorHubPreviewOut)
def preview_operatorhub_import(
    _importer: Importer, db: Db, body: OperatorHubPreviewIn
) -> OperatorHubPreviewOut:
    """Extract OperatorHub SOP metadata (SELECT-only) and preview import readiness.

    Does not create or update Document Control records.
    """
    try:
        result = operatorhub_import.preview_operatorhub(
            db, resolutions=body.row_resolutions
        )
    except OperatorHubSourceError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except operatorhub_import.OperatorHubImportError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except register_service.DocumentRuleError as error:
        db.rollback()
        raise _operatorhub_rule_error(error) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None
    except Exception:
        logger.exception("operatorhub import preview failed")
        db.rollback()
        raise _error(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "operatorhub_preview_failed",
            "OperatorHub import preview failed.",
        ) from None
    db.rollback()
    return result


@router.post("/imports/operatorhub/approvals", response_model=ImportApprovalOut)
def create_operatorhub_import_approval(
    importer: Importer, db: Db, body: OperatorHubApprovalCreateIn
) -> ImportApprovalOut:
    """Bind approval to the current OperatorHub extract fingerprint and resolutions."""
    try:
        result = operatorhub_import.create_approval(
            db,
            approved_source_ids=body.approved_source_ids,
            resolutions=body.row_resolutions,
            actor=_actor(importer),
        )
        return _commit(db, result)
    except OperatorHubSourceError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except operatorhub_import.OperatorHubImportError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except register_service.DocumentRuleError as error:
        db.rollback()
        raise _operatorhub_rule_error(error) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None


@router.post(
    "/imports/operatorhub/approvals/{approval_id}/execute",
    response_model=ImportRunDetailOut,
)
def execute_operatorhub_import(
    importer: Importer,
    db: Db,
    approval_id: uuid.UUID,
    body: OperatorHubExecuteIn,
) -> ImportRunDetailOut:
    """Re-extract, revalidate, and import approved SOPs. Requires confirm=true."""
    if not body.confirm:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "confirmation_required",
            "Confirm that approved OperatorHub SOPs should be created or updated.",
        )
    try:
        result = operatorhub_import.execute_import(
            db,
            approval_id,
            confirm=body.confirm,
            approved_source_ids=body.approved_source_ids,
            resolutions=body.row_resolutions,
            actor=_actor(importer),
        )
        return _commit(db, result)
    except OperatorHubSourceError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except operatorhub_import.OperatorHubImportError as error:
        if error.error == "import_failed":
            try:
                db.commit()
            except SQLAlchemyError:
                logger.exception("operatorhub import failed-run history commit failed")
                db.rollback()
        else:
            db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except register_service.DocumentRuleError as error:
        db.rollback()
        raise _operatorhub_rule_error(error) from None
    except SQLAlchemyError:
        logger.exception("operatorhub import execute failed")
        db.rollback()
        raise _database_unavailable() from None


@router.get("/imports/operatorhub/runs", response_model=ImportRunListOut)
def list_operatorhub_import_runs(_importer: Importer, db: Db) -> ImportRunListOut:
    try:
        return operatorhub_import.list_operatorhub_runs(db)
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None


@router.get("/imports/operatorhub/runs/{run_id}", response_model=ImportRunDetailOut)
def get_operatorhub_import_run(
    _importer: Importer, db: Db, run_id: uuid.UUID
) -> ImportRunDetailOut:
    try:
        return operatorhub_import.verify_import_run(db, run_id)
    except operatorhub_import.OperatorHubImportError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None


@router.post(
    "/imports/operatorhub-roster/preview",
    response_model=OperatorHubRosterPreviewOut,
)
def preview_operatorhub_roster_import(
    _importer: RosterImporter, db: Db, body: OperatorHubRosterPreviewIn
) -> OperatorHubRosterPreviewOut:
    """Extract OperatorHub employees (SELECT-only) and preview roster import readiness.

    Does not create or update Document Control roster records.
    """
    try:
        result = operatorhub_roster_import.preview_roster(
            db, resolutions=body.row_resolutions
        )
    except OperatorHubSourceError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except operatorhub_roster_import.OperatorHubRosterImportError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None
    except Exception:
        logger.exception("operatorhub roster import preview failed")
        db.rollback()
        raise _error(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "operatorhub_roster_preview_failed",
            "OperatorHub roster import preview failed.",
        ) from None
    db.rollback()
    return result


@router.post(
    "/imports/operatorhub-roster/approvals",
    response_model=ImportApprovalOut,
)
def create_operatorhub_roster_import_approval(
    importer: RosterImporter, db: Db, body: OperatorHubRosterApprovalCreateIn
) -> ImportApprovalOut:
    """Bind approval to the current OperatorHub employee extract fingerprint."""
    try:
        result = operatorhub_roster_import.create_approval(
            db,
            approved_source_ids=body.approved_source_ids,
            resolutions=body.row_resolutions,
            actor=_actor(importer),
        )
        return _commit(db, result)
    except OperatorHubSourceError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except operatorhub_roster_import.OperatorHubRosterImportError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None


@router.post(
    "/imports/operatorhub-roster/approvals/{approval_id}/execute",
    response_model=ImportRunDetailOut,
)
def execute_operatorhub_roster_import(
    importer: RosterImporter,
    db: Db,
    approval_id: uuid.UUID,
    body: OperatorHubRosterExecuteIn,
) -> ImportRunDetailOut:
    """Re-extract, revalidate, and import approved employees. Requires confirm=true."""
    if not body.confirm:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "confirmation_required",
            "Confirm that approved OperatorHub employees should be created or updated.",
        )
    try:
        result = operatorhub_roster_import.execute_import(
            db,
            approval_id,
            confirm=body.confirm,
            approved_source_ids=body.approved_source_ids,
            resolutions=body.row_resolutions,
            actor=_actor(importer),
        )
        return _commit(db, result)
    except OperatorHubSourceError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except operatorhub_roster_import.OperatorHubRosterImportError as error:
        if error.error == "import_failed":
            try:
                db.commit()
            except SQLAlchemyError:
                logger.exception(
                    "operatorhub roster import failed-run history commit failed"
                )
                db.rollback()
        else:
            db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        logger.exception("operatorhub roster import execute failed")
        db.rollback()
        raise _database_unavailable() from None


@router.get(
    "/imports/operatorhub-roster/runs",
    response_model=ImportRunListOut,
)
def list_operatorhub_roster_import_runs(
    _importer: RosterImporter, db: Db
) -> ImportRunListOut:
    try:
        return operatorhub_roster_import.list_roster_runs(db)
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None


@router.get(
    "/imports/operatorhub-roster/runs/{run_id}",
    response_model=ImportRunDetailOut,
)
def get_operatorhub_roster_import_run(
    _importer: RosterImporter, db: Db, run_id: uuid.UUID
) -> ImportRunDetailOut:
    try:
        return operatorhub_roster_import.verify_import_run(db, run_id)
    except operatorhub_roster_import.OperatorHubRosterImportError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from None
    except SQLAlchemyError:
        db.rollback()
        raise _database_unavailable() from None


@router.post("/reviews/{review_id}/reassign", response_model=DocumentReviewOut)
def reassign_document_review(
    manager: ReviewManager, db: Db, review_id: int, body: DocumentReviewReassign
) -> DocumentReviewOut:
    try:
        return _commit(db, review_service.reassign(db, review_id, body, _actor(manager)))
    except _review_write_errors() as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/reviews/{review_id}/assignment-groups", response_model=DocumentReviewOut)
def assign_review_groups(
    manager: ReviewManager, db: Db, review_id: int, body: ReviewGroupAssignIn
) -> DocumentReviewOut:
    """Assign one or more roster groups and expand active membership snapshots."""
    try:
        assignment_service.assign_groups(
            db,
            review_id,
            body,
            _actor(manager),
            lock_review=review_service.lock_review_for_assignment,
        )
        db.flush()
        result = review_service.get_review(db, review_id)
        return _commit(db, result)
    except (
        *_review_write_errors(),
        assignment_service.AssignmentRuleError,
        assignment_service.AssignmentNotFoundError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


def _commit_round(db: Session, review_id: int) -> DocumentReviewOut:
    db.flush()
    return _commit(db, review_service.get_review(db, review_id))


@router.post("/reviews/{review_id}/rounds", response_model=DocumentReviewOut)
def create_review_round(
    manager: ReviewManager, db: Db, review_id: int, body: ReviewRoundCreate
) -> DocumentReviewOut:
    """Open the first employee review round for selected people, groups, or both."""
    try:
        review_round_service.create_round(
            db,
            review_id,
            body,
            _actor(manager),
            lock_review=review_service.lock_review_for_assignment,
        )
        return _commit_round(db, review_id)
    except (
        *_review_write_errors(),
        assignment_service.AssignmentRuleError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/reviews/{review_id}/rounds/assignees", response_model=DocumentReviewOut)
def add_review_round_assignees(
    manager: ReviewManager, db: Db, review_id: int, body: ReviewRoundAssignees
) -> DocumentReviewOut:
    """Add individuals, groups, or both to the open review round."""
    try:
        review_round_service.add_assignees(
            db,
            review_id,
            body,
            _actor(manager),
            lock_review=review_service.lock_review_for_assignment,
        )
        return _commit_round(db, review_id)
    except (
        *_review_write_errors(),
        assignment_service.AssignmentRuleError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post("/reviews/{review_id}/rounds/follow-up", response_model=DocumentReviewOut)
def start_follow_up_review_round(
    manager: ReviewManager, db: Db, review_id: int, body: ReviewRoundFollowUp
) -> DocumentReviewOut:
    """Open a follow-up round after required document changes are completed."""
    try:
        review_round_service.start_follow_up(
            db,
            review_id,
            body,
            _actor(manager),
            lock_review=review_service.lock_review_for_assignment,
        )
        return _commit_round(db, review_id)
    except (
        *_review_write_errors(),
        assignment_service.AssignmentRuleError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/reviews/{review_id}/assignment-groups/{group_assignment_id}/remove",
    response_model=DocumentReviewOut,
)
def remove_review_group_assignment(
    manager: ReviewManager,
    db: Db,
    review_id: int,
    group_assignment_id: int,
    body: DocumentReviewVersioned,
) -> DocumentReviewOut:
    """Soft-remove a group from the review; keep expanded employee history."""
    try:
        assignment_service.remove_group_assignment(
            db,
            review_id,
            group_assignment_id,
            body.version,
            _actor(manager),
            lock_review=review_service.lock_review_for_assignment,
        )
        db.flush()
        result = review_service.get_review(db, review_id)
        return _commit(db, result)
    except (
        *_review_write_errors(),
        assignment_service.AssignmentRuleError,
        assignment_service.AssignmentNotFoundError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error


@router.patch(
    "/reviews/{review_id}/employee-assignments/{assignment_id}",
    response_model=DocumentReviewOut,
)
def update_review_employee_assignment(
    principal: Annotated[
        UserPrincipal,
        Depends(
            require_any_permission(
                Permission.DOCUMENT_CONTROL_MANAGE_REVIEWS,
                Permission.DOCUMENT_CONTROL_REVIEW,
            )
        ),
    ],
    db: Db,
    review_id: int,
    assignment_id: int,
    body: ReviewEmployeeAssignmentUpdate,
) -> DocumentReviewOut:
    """Set Pending / Completed / Excused on a frozen employee assignment."""
    try:
        assignment_service.update_employee_assignment(
            db,
            review_id,
            assignment_id,
            body,
            _actor(principal),
            lock_review=review_service.lock_review_for_assignment,
            require_assigned_reviewer=not principal.has(Permission.DOCUMENT_CONTROL_MANAGE_REVIEWS),
        )
        db.flush()
        result = review_service.get_review(db, review_id)
        return _commit(db, result)
    except (
        *_review_write_errors(),
        assignment_service.AssignmentRuleError,
        assignment_service.AssignmentNotFoundError,
    ) as error:
        db.rollback()
        if (
            isinstance(error, assignment_service.AssignmentRuleError)
            and error.error == "not_assigned_reviewer"
        ):
            raise _error(
                status.HTTP_403_FORBIDDEN,
                "permission_denied",
                error.message,
            ) from error
        raise _write_error(error) from error


@router.post(
    "/review-assignment-preview",
    response_model=AssignmentPreviewOut,
)
def preview_review_assignment_selection(
    manager: ReviewManager,
    db: Db,
    body: AssignmentPreviewIn,
) -> AssignmentPreviewOut:
    """Preview unique roster employees for groups, shifts, functions, and individuals."""
    try:
        return assignment_selection.preview_selection(
            db,
            body,
            assignment_date=body.assignment_date.isoformat() if body.assignment_date else None,
            due_date=body.due_date.isoformat() if body.due_date else None,
        )
    except assignment_selection.SelectionRuleError as error:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            error.error,
            error.message,
            field=error.field,
        ) from error


@router.post(
    "/reviews/{review_id}/confirm-review-assignments",
    response_model=ConfirmReviewAssignmentsOut,
)
def confirm_review_assignments(
    manager: ReviewManager,
    db: Db,
    review_id: int,
    body: ConfirmReviewAssignmentsIn,
) -> ConfirmReviewAssignmentsOut:
    """Confirm roster selection, freeze assignment snapshots, and queue notifications."""
    try:
        result = review_round_service.confirm_review_assignments(
            db,
            review_id,
            body,
            _actor(manager),
            lock_review=review_service.lock_review_for_assignment,
        )
        return _commit(db, result)
    except (
        review_service.ReviewNotFoundError,
        review_service.ReviewRuleError,
        review_service.ReviewConflictError,
        assignment_service.AssignmentRuleError,
        assignment_selection.SelectionRuleError,
        assignment_notifications.AssignmentNotifyError,
    ) as error:
        db.rollback()
        raise _write_error(error) from error
    except Exception as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/reviews/{review_id}/confirm-assignments-notify",
    response_model=ConfirmAssignmentsNotifyOut,
)
def confirm_assignments_and_notify(
    manager: ReviewManager,
    db: Db,
    review_id: int,
    body: ConfirmAssignmentsNotifyIn,
) -> ConfirmAssignmentsNotifyOut:
    """Confirm SOP employee assignments and queue SharePoint notification emails.

    Never calls Resend. The workflow is disabled by default; events still record
    for audit. Does not mark reviews complete.
    """
    try:
        result = assignment_notifications.confirm_assignments_and_notify(
            db,
            review_id=review_id,
            round_id=body.round_id,
            confirm=body.confirm,
            actor=_actor(manager),
        )
        return _commit(db, result)
    except assignment_notifications.AssignmentNotifyError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from error
    except Exception as error:
        db.rollback()
        raise _write_error(error) from error


@router.post(
    "/reviews/{review_id}/employee-assignments/{assignment_id}/resend-notification",
    response_model=AssignmentNotifyRecipientOut,
)
def resend_assignment_notification(
    manager: ReviewManager,
    db: Db,
    review_id: int,
    assignment_id: int,
) -> AssignmentNotifyRecipientOut:
    """Resend a failed or eligible skipped assignment notification (outbox only)."""
    try:
        result = assignment_notifications.resend_assignment_notification(
            db,
            review_id=review_id,
            assignment_id=assignment_id,
            actor=_actor(manager),
        )
        return _commit(db, result)
    except assignment_notifications.AssignmentNotifyError as error:
        db.rollback()
        raise _error(error.status_code, error.error, error.message) from error
    except Exception as error:
        db.rollback()
        raise _write_error(error) from error
