"""ORM models.

Import every model module here so Alembic autogenerate sees the full metadata.
"""

from app.audit.models import AuditEvent
from app.auth.models import (
    AuthSession,
    PasswordToken,
    PermissionDefinition,
    Role,
    RolePermission,
    User,
    UserRole,
)
from app.db.base import Base
from app.documents.models import (
    ControlledDocument,
    Department,
    DocumentClassification,
    DocumentImportApproval,
    DocumentImportRun,
    DocumentImportRunRow,
    DocumentReview,
    DocumentReviewAction,
)
from app.ingestion.models import IngestionBatch
from app.notifications.models import (
    EmailDelivery,
    EmailDeliveryAttempt,
    EmailTemplate,
    EmailTemplateRevision,
    NotificationEvent,
    NotificationEventType,
    NotificationOutbox,
    NotificationSettings,
    NotificationWorkflow,
    WorkflowRecipientRule,
)
from app.quality.car.models import Car, CarAction, CarApproval, CarReference, CarWhyStep
from app.quality.cost.models import CostMonthlyFact, CostRecord, CostRecordReference
from app.quality.moisture.models import FinishingMeasurement
from app.safety.behavior.models import AnnualBehaviorCount, BehaviorCategory
from app.safety.contacts.models import ContactSupervisor, SupervisorSafetyContact
from app.safety.imports.models import ImportRun
from app.safety.models import MetricCategory, MetricSection, MonthlyMetricValue
from app.safety.observations.models import Observation, ObservationCategory
from app.safety.performance.models import PerformanceAnnualLegacy, PerformanceHours
from app.safety.psm.models import (
    PsmAction,
    PsmActionUpdate,
    PsmAttachment,
    PsmAttachmentContent,
    PsmDepartment,
    PsmElement,
    PsmNotification,
    PsmNotificationSettings,
    PsmProcessNode,
    PsmRecommendation,
    PsmScenario,
    PsmStudy,
    PsmStudyArea,
    PsmStudyType,
)
from app.safety.records.models import IncidentRecord
from app.safety.trir.models import TrirAnnualFact

__all__ = [
    "AnnualBehaviorCount",
    "AuditEvent",
    "AuthSession",
    "Base",
    "BehaviorCategory",
    "Car",
    "CarAction",
    "CarApproval",
    "CarReference",
    "CarWhyStep",
    "ContactSupervisor",
    "CostMonthlyFact",
    "EmailDelivery",
    "EmailDeliveryAttempt",
    "EmailTemplate",
    "EmailTemplateRevision",
    "CostRecord",
    "CostRecordReference",
    "ControlledDocument",
    "Department",
    "DocumentClassification",
    "DocumentImportApproval",
    "DocumentImportRun",
    "DocumentImportRunRow",
    "DocumentReview",
    "DocumentReviewAction",
    "FinishingMeasurement",
    "ImportRun",
    "IncidentRecord",
    "IngestionBatch",
    "MetricCategory",
    "MetricSection",
    "MonthlyMetricValue",
    "NotificationEvent",
    "NotificationEventType",
    "NotificationOutbox",
    "NotificationSettings",
    "NotificationWorkflow",
    "Observation",
    "ObservationCategory",
    "PasswordToken",
    "PerformanceAnnualLegacy",
    "PerformanceHours",
    "PermissionDefinition",
    "PsmAction",
    "PsmActionUpdate",
    "PsmAttachment",
    "PsmAttachmentContent",
    "PsmDepartment",
    "PsmElement",
    "PsmNotification",
    "PsmNotificationSettings",
    "PsmProcessNode",
    "PsmRecommendation",
    "PsmScenario",
    "PsmStudy",
    "PsmStudyArea",
    "PsmStudyType",
    "Role",
    "RolePermission",
    "SupervisorSafetyContact",
    "TrirAnnualFact",
    "User",
    "UserRole",
    "WorkflowRecipientRule",
]
