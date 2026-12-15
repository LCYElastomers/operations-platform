"""Document Control controlled values.

Codes are stored; labels are shown. Changing a label changes no data. Document
types live here until an administration UI persists them; departments are also
seeded into ``documents.departments`` by migration 0021. Document status and
source catalogs are reference data for the controlled-document register
(DOCCTRL-030); they are not hard-coded into PostgreSQL enums.
"""

from typing import Literal

DocumentTypeCode = Literal[
    "sop",
    "work_instruction",
    "policy",
    "procedure",
    "form",
    "checklist",
    "manual",
    "method",
    "matrix",
    "register",
    "map",
    "evaluation",
    "reference",
    "chart",
    "rms",
    "other",
]

DOCUMENT_TYPES: dict[str, str] = {
    "sop": "SOP",
    "work_instruction": "Work Instruction",
    "policy": "Policy",
    "procedure": "Procedure",
    "form": "Form",
    "checklist": "Checklist",
    "manual": "Manual",
    "method": "Method",
    "matrix": "Matrix",
    "register": "Register",
    "map": "Map",
    "evaluation": "Evaluation",
    "reference": "Reference",
    "chart": "Chart",
    "rms": "RMS",
    "other": "Other",
}

DEFAULT_DOCUMENT_TYPE: DocumentTypeCode = "sop"

# Production SOP workspace uses this department code; Quality Management System excludes it.
PRODUCTION_DEPARTMENT_CODE = "PROD"
DepartmentScope = Literal["all", "production", "departments"]

DocumentStatusCode = Literal["draft", "active", "inactive", "archived"]

DOCUMENT_STATUSES: dict[str, str] = {
    "draft": "Draft",
    "active": "Active",
    "inactive": "Inactive",
    "archived": "Archived",
}

DEFAULT_DOCUMENT_STATUS: DocumentStatusCode = "active"

DocumentSourceCode = Literal["manual", "operatorhub", "spreadsheet"]

DOCUMENT_SOURCES: dict[str, str] = {
    "manual": "Manual",
    "operatorhub": "OperatorHub",
    "spreadsheet": "Spreadsheet",
}

DEFAULT_DOCUMENT_SOURCE: DocumentSourceCode = "manual"

ReviewComplianceCode = Literal["current", "due_soon", "overdue", "unscheduled"]

REVIEW_COMPLIANCE_LABELS: dict[str, str] = {
    "current": "Current",
    "due_soon": "Due Soon",
    "overdue": "Overdue",
    "unscheduled": "Unscheduled",
}

# OperatorHub-aligned review window (America/Chicago calendar dates).
DUE_SOON_DAYS = 30
# Default employee/operator review window for a new review cycle / round.
# Document anniversary scheduling (due_next / frequency) stays independent.
EMPLOYEE_REVIEW_WINDOW_DAYS = 14
DEFAULT_REVIEW_FREQUENCY_DAYS = 365

ReviewFrequencyUnit = Literal["days", "months", "years"]

REVIEW_FREQUENCY_UNITS: dict[str, str] = {
    "days": "Days",
    "months": "Months",
    "years": "Years",
}

DEFAULT_REVIEW_FREQUENCY_UNIT: ReviewFrequencyUnit = "days"

MetadataVerificationStatusCode = Literal["verified", "needs_verification"]

METADATA_VERIFICATION_STATUSES: dict[str, str] = {
    "verified": "Verified",
    "needs_verification": "Needs Verification",
}

DEFAULT_METADATA_VERIFICATION_STATUS: MetadataVerificationStatusCode = "verified"

# Soft Excel-import metadata exceptions that may be exception-approved without
# inventing frequencies or rewriting source due dates.
METADATA_EXCEPTION_CODES: frozenset[str] = frozenset(
    {
        "frequency_confirmation_required",
        "unrecognized_frequency",
        "missing_frequency",
        "schedule_inconsistent",
        "missing_status",
        "unsupported_status",
    }
)

METADATA_ISSUE_LABELS: dict[str, str] = {
    "frequency_confirmation_required": "Review frequency needs confirmation",
    "unrecognized_frequency": "Review frequency was not recognized",
    "missing_frequency": "Review frequency is missing",
    "schedule_inconsistent": "Next review date does not match frequency",
    "missing_status": "Document status was missing (defaulted to Active)",
    "unsupported_status": "Document status was unsupported (defaulted to Active)",
}

# Seeded by migration 0025 into documents.document_classifications
# (code, name, display_order). Admins may add/edit/deactivate rows.
CLASSIFICATIONS: tuple[tuple[str, str, int], ...] = (
    ("CTRL", "Controlled", 1),
    ("REF", "Reference", 2),
    ("EXT", "External", 3),
    ("INFO", "Informational", 4),
)

# Seeded by migration 0026. Codes match approved document prefixes.
PREFIX_CLASSIFICATIONS: tuple[tuple[str, str, int], ...] = (
    ("CSR", "Customer Service", 10),
    ("EMS", "Environmental Management System", 11),
    ("MANT", "Maintenance", 12),
    ("LAB", "Quality Control / Laboratory", 13),
    ("PSM", "Process Safety Management", 14),
    ("QMS", "Quality Management System", 15),
    ("RMS", "Raw Material Specification", 16),
    ("SMS", "Safety Management System", 17),
    ("TS", "Technical Service", 18),
    ("WHS", "Warehouse", 19),
    ("IMS", "Integrated Management System", 21),
)

# Seeded by migration 0027. Available for create/edit/import; never auto-assigned.
GENERAL_CLASSIFICATION: tuple[str, str, str, int] = (
    "GEN",
    "General / Unclassified",
    "Plant-wide, cross-departmental, or not-yet-classified controlled documents",
    20,
)

# Approved nonstandard document numbers preserved as entered (casefold key).
NONSTANDARD_DOCUMENT_NUMBERS: frozenset[str] = frozenset({"n/a"})

CLASSIFICATION_CODE_PATTERN = "^[A-Z][A-Z0-9]{1,15}$"
MAX_CLASSIFICATION_NAME = 200
MAX_CLASSIFICATION_DESCRIPTION = 1000
MAX_CLASSIFICATION_CODE_LENGTH = 16

# Seeded by migration 0021 into documents.departments (code, name, display_order).
DEPARTMENTS: tuple[tuple[str, str, int], ...] = (
    ("PROD", "Production", 1),
    ("QUAL", "Quality", 2),
    ("MAINT", "Maintenance", 3),
    ("ENV", "Environmental", 4),
    ("LAB", "Laboratory", 5),
    ("SAFE", "Safety", 6),
    ("ENG", "Engineering", 7),
    ("IT", "Information Technology", 8),
)

# Additive departments from migration 0026 (DOCCTRL-065B-MAPPING).
PREFIX_DEPARTMENTS: tuple[tuple[str, str, int], ...] = (
    ("CSR", "Customer Service", 9),
    ("LOG", "Logistics", 10),
)

# Document prefix → (classification code, owning department code).
# MANT is the only approved Maintenance document prefix; MAINT is not.
DOCUMENT_PREFIX_MAP: dict[str, tuple[str, str]] = {
    "CSR": ("CSR", "CSR"),
    "EMS": ("EMS", "ENV"),
    "MANT": ("MANT", "MAINT"),
    "LAB": ("LAB", "LAB"),
    "PSM": ("PSM", "SAFE"),
    "QMS": ("QMS", "QUAL"),
    "RMS": ("RMS", "QUAL"),
    "SMS": ("SMS", "SAFE"),
    "TS": ("TS", "ENG"),
    "WHS": ("WHS", "LOG"),
    "IMS": ("IMS", "QUAL"),
}

# Workbook Column A labels → expected owning department code (conflict checks).
WORKBOOK_GROUP_DEPARTMENTS: dict[str, str] = {
    "customer service": "CSR",
    "environmental management system": "ENV",
    "maintenance": "MAINT",
    "quality control (lab)": "LAB",
    "quality control / laboratory": "LAB",
    "process safety management": "SAFE",
    "quality management system": "QUAL",
    "raw material specification": "QUAL",
    "safety management system": "SAFE",
    "technical service": "ENG",
    "warehouse": "LOG",
    "integrated management system": "QUAL",
}

DEPARTMENT_CODE_PATTERN = "^[A-Z][A-Z0-9]{1,15}$"
MAX_DEPARTMENT_NAME = 200
MAX_DEPARTMENT_DESCRIPTION = 1000
MAX_DEPARTMENT_CODE_LENGTH = 16

MAX_DOCUMENT_NUMBER = 100
MAX_DOCUMENT_TITLE = 500
MAX_DOCUMENT_REVISION = 50
MAX_DOCUMENT_OWNER = 200
MAX_DOCUMENT_NOTES = 4000
MAX_SHAREPOINT_URL = 2000
MAX_SOURCE_ID = 200
MAX_ARCHIVE_REASON = 1000
MAX_SCHEDULE_CHANGE_REASON = 1000

# Display label when controlled_documents.revision is NULL (never invent a value).
REVISION_NOT_VERIFIED_LABEL = "Not Verified"


def format_revision_display(revision: str | None) -> str:
    text = (revision or "").strip()
    return text if text else REVISION_NOT_VERIFIED_LABEL

# Postgres expression matching ``normalize_document_number_key`` in service.
DOCUMENT_NUMBER_KEY_SQL = "lower(regexp_replace(btrim(document_number), '\\s+', ' ', 'g'))"

# --- Review lifecycle (DOCCTRL-040) ---

ReviewStatus = Literal[
    "scheduled",
    "in_review",
    "changes_required",
    "ready_for_signoff",
    "pending_approval",
    "completed",
]

REVIEW_STATUSES: dict[str, str] = {
    "scheduled": "Scheduled",
    "in_review": "In Review",
    "changes_required": "Changes Required",
    "ready_for_signoff": "Ready for Sign-Off",
    "pending_approval": "Pending Approval",
    "completed": "Completed",
}

OPEN_REVIEW_STATUSES = frozenset(
    status for status in REVIEW_STATUSES if status != "completed"
)

ReviewOutcome = Literal["no_change", "changes_completed"]

REVIEW_OUTCOMES: dict[str, str] = {
    "no_change": "No Change",
    "changes_completed": "Changes Completed",
}

ReviewActionStatus = Literal["open", "resolved"]

REVIEW_ACTION_STATUSES: dict[str, str] = {
    "open": "Open",
    "resolved": "Resolved",
}

MAX_REVIEW_NOTES = 5000
MAX_REVIEW_ACTION_TEXT = 4000
MAX_RESOLUTION_NOTES = 4000

# --- Review roster / assignment groups (DOCCTRL-085) ---

EmployeeSourceSystem = Literal["OPERATORHUB", "MUNDY_MOM", "MANUAL"]

EMPLOYEE_SOURCE_SYSTEMS: dict[str, str] = {
    "OPERATORHUB": "OperatorHub",
    "MUNDY_MOM": "Mundy MOM",
    "MANUAL": "Manual",
}

ReviewShiftCode = Literal["A", "B", "C", "D"]

REVIEW_SHIFTS: dict[str, str] = {
    "A": "Shift A",
    "B": "Shift B",
    "C": "Shift C",
    "D": "Shift D",
}

ReviewGroupFunction = Literal["FINISHING", "REACTION", "SUPERVISOR"]

REVIEW_GROUP_FUNCTIONS: dict[str, str] = {
    "FINISHING": "Finishing",
    "REACTION": "Reaction",
    "SUPERVISOR": "Supervisor",
}

# (code, name, shift, function, display_order) — keep equal to migration 0032 seed.
SEED_REVIEW_GROUPS: tuple[tuple[str, str, str, str, int], ...] = (
    ("A_FINISHING", "A Finishing", "A", "FINISHING", 10),
    ("A_REACTION", "A Reaction", "A", "REACTION", 20),
    ("A_SUPERVISOR", "A Supervisor", "A", "SUPERVISOR", 30),
    ("B_FINISHING", "B Finishing", "B", "FINISHING", 40),
    ("B_REACTION", "B Reaction", "B", "REACTION", 50),
    ("B_SUPERVISOR", "B Supervisor", "B", "SUPERVISOR", 60),
    ("C_FINISHING", "C Finishing", "C", "FINISHING", 70),
    ("C_REACTION", "C Reaction", "C", "REACTION", 80),
    ("C_SUPERVISOR", "C Supervisor", "C", "SUPERVISOR", 90),
    ("D_FINISHING", "D Finishing", "D", "FINISHING", 100),
    ("D_REACTION", "D Reaction", "D", "REACTION", 110),
    ("D_SUPERVISOR", "D Supervisor", "D", "SUPERVISOR", 120),
)

REVIEW_GROUP_CODE_PATTERN = r"^[A-Z][A-Z0-9_]{1,31}$"
MAX_EMPLOYEE_FULL_NAME = 200
MAX_EMPLOYEE_FIRST_NAME = 100
MAX_EMPLOYEE_LAST_NAME = 100
MAX_EMPLOYEE_NUMBER = 64
MAX_EMPLOYEE_ORGANIZATION = 200
MAX_EMPLOYEE_EMAIL = 320
LCY_EMAIL_DOMAIN = "lcygroup.com"

# Origin of roster email addresses (nullable when email is null).
EMPLOYEE_EMAIL_ORIGINS: dict[str, str] = {
    "operatorhub": "OperatorHub",
    "manual": "Manual",
    "generated": "Generated",
}

# Origin of first/last name parts (nullable when parts were never set).
EMPLOYEE_NAME_ORIGINS: dict[str, str] = {
    "operatorhub": "OperatorHub",
    "manual": "Manual",
    "parsed": "Parsed",
}

EMPLOYEE_NAME_PARSE_STATUSES: dict[str, str] = {
    "ok": "OK",
    "needs_review": "Needs review",
}

# Assignment notification delivery status (not review completion).
ASSIGNMENT_NOTIFICATION_STATUSES: dict[str, str] = {
    "not_requested": "Not requested",
    "queued": "Queued",
    "skipped_no_email": "Needs paper (no email)",
    "skipped_unverified_email": "Skipped (unverified generated email)",
    "skipped_inactive": "Skipped (inactive)",
    "skipped_invalid_link": "Skipped (invalid SharePoint link)",
    "failed": "Failed",
    "notified": "Notified",
}
MAX_EXTERNAL_SOURCE_ID = 200
MAX_FUNCTIONAL_AREA = 64
MAX_REVIEW_GROUP_NAME = 200
MAX_REVIEW_GROUP_DESCRIPTION = 1000

# --- Review group / employee assignments (DOCCTRL-086) ---

ReviewAssignmentStatus = Literal["pending", "completed", "excused"]

REVIEW_ASSIGNMENT_STATUSES: dict[str, str] = {
    "pending": "Pending",
    "completed": "Completed",
    "excused": "Excused",
}

MAX_EXCUSED_REASON = 1000

# --- Employee review rounds within one document review cycle ---

ReviewRoundStatus = Literal["open", "closed"]

REVIEW_ROUND_STATUSES: dict[str, str] = {
    "open": "Open",
    "closed": "Closed",
}

ReviewRoundKind = Literal["initial", "follow_up"]

REVIEW_ROUND_KINDS: dict[str, str] = {
    "initial": "Initial",
    "follow_up": "Follow-up",
}
