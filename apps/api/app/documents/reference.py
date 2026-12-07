"""Document Control controlled values.

Codes are stored; labels are shown. Changing a label changes no data. Document
types live here until an administration UI persists them; departments are also
seeded into ``documents.departments`` by migration 0021.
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
    "other": "Other",
}

DEFAULT_DOCUMENT_TYPE: DocumentTypeCode = "sop"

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

DEPARTMENT_CODE_PATTERN = "^[A-Z][A-Z0-9]{1,15}$"
MAX_DEPARTMENT_NAME = 200
MAX_DEPARTMENT_DESCRIPTION = 1000
MAX_DEPARTMENT_CODE_LENGTH = 16
