"""document control roster email and assignment notify

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-15 15:00:00

Additive:
- Optional email (+ origin) on documents.review_employees
- Notification status columns on documents.review_employee_assignments
- Disabled-by-default SOP assignment notification event/template/workflow

Does not enable live email delivery. Does not change Safety/Quality.
Does not write to OperatorHub.
"""

# ruff: noqa: S608, E501

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0038"
down_revision: str | Sequence[str] | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOCUMENTS = "documents"
NOTIFICATIONS = "notifications"
ACTOR = "migration-0038"
EMPLOYEES = "review_employees"
ASSIGNMENTS = "review_employee_assignments"

EMAIL_ORIGINS = ("operatorhub", "manual")
NOTIFICATION_STATUSES = (
    "not_requested",
    "queued",
    "skipped_no_email",
    "skipped_inactive",
    "skipped_invalid_link",
    "failed",
    "notified",
)

ASSIGNMENT_NOTIFY_VARS: tuple[str, ...] = (
    "recipient.name",
    "recipient.email",
    "app.base_url",
    "event.occurred_at",
    "entity.reference",
    "entity.url",
    "document.number",
    "document.title",
    "document.department",
    "document.type",
    "document.owner",
    "document.sharepoint_url",
    "review.due_date",
    "review.status",
    "review.url",
    "review.round_number",
    "review.assignment_date",
    "assigned_employee.name",
    "assigned_reviewer.name",
    "assignment.instructions",
)

EVENT_CODE = "document_control.sop_assignment.notified"
WORKFLOW_CODE = "document_control.sop_assignment.notified.employee"


def _in(values: Sequence[str]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


def _context_schema(variables: tuple[str, ...]) -> dict[str, Any]:
    return {"variables": list(variables)}


def upgrade() -> None:
    op.add_column(
        EMPLOYEES,
        sa.Column("email", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        EMPLOYEES,
        sa.Column("email_origin", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        "ck_review_employees_email_len",
        EMPLOYEES,
        "email IS NULL OR char_length(btrim(email)) BETWEEN 3 AND 320",
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        "ck_review_employees_email_origin",
        EMPLOYEES,
        f"email_origin IS NULL OR email_origin IN {_in(EMAIL_ORIGINS)}",
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        "ck_review_employees_email_origin_pair",
        EMPLOYEES,
        "(email IS NULL AND email_origin IS NULL) OR (email IS NOT NULL AND email_origin IS NOT NULL)",
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_review_employees_email",
        EMPLOYEES,
        ["email"],
        unique=False,
        schema=DOCUMENTS,
        postgresql_where=sa.text("email IS NOT NULL"),
    )

    op.add_column(
        ASSIGNMENTS,
        sa.Column(
            "notification_status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'not_requested'"),
        ),
        schema=DOCUMENTS,
    )
    op.add_column(
        ASSIGNMENTS,
        sa.Column("notified_email", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        ASSIGNMENTS,
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        schema=DOCUMENTS,
    )
    op.add_column(
        ASSIGNMENTS,
        sa.Column("notification_error", sa.Text(), nullable=True),
        schema=DOCUMENTS,
    )
    op.create_check_constraint(
        "ck_review_employee_assignments_notification_status",
        ASSIGNMENTS,
        f"notification_status IN {_in(NOTIFICATION_STATUSES)}",
        schema=DOCUMENTS,
    )
    op.create_index(
        "ix_review_employee_assignments_notification_status",
        ASSIGNMENTS,
        ["notification_status"],
        unique=False,
        schema=DOCUMENTS,
    )

    # --- Disabled-by-default notification seed ---
    op.bulk_insert(
        sa.table(
            "notification_event_types",
            sa.column("code", sa.Text),
            sa.column("display_name", sa.Text),
            sa.column("module_code", sa.Text),
            sa.column("description", sa.Text),
            sa.column("context_schema_json", postgresql.JSONB),
            sa.column("active", sa.Boolean),
            schema=NOTIFICATIONS,
        ),
        [
            {
                "code": EVENT_CODE,
                "display_name": "Document Control SOP assignment notified",
                "module_code": "documentControl",
                "description": (
                    "An employee was notified about an SOP review assignment "
                    "(SharePoint link). Disabled until Email Admin publishes "
                    "the template and enables the workflow."
                ),
                "context_schema_json": _context_schema(ASSIGNMENT_NOTIFY_VARS),
                "active": True,
            }
        ],
    )

    subject = "SOP Review Assignment: {{document.number}}"
    html = """\
<p>Hello {{assigned_employee.name}},</p>
<p>You have been assigned to review the following controlled SOP:</p>
<ul>
  <li><strong>SOP number:</strong> {{document.number}}</li>
  <li><strong>Title:</strong> {{document.title}}</li>
  <li><strong>Review round:</strong> {{review.round_number}}</li>
  <li><strong>Assignment date:</strong> {{review.assignment_date}}</li>
  <li><strong>Review deadline:</strong> {{review.due_date}}</li>
</ul>
<p><a href="{{document.sharepoint_url}}">Open the controlled SharePoint document</a></p>
<p>{{assignment.instructions}}</p>
<p>This message does not complete your review. Submit feedback through the process your supervisor provided.</p>
"""
    text_body = """\
Hello {{assigned_employee.name}},

You have been assigned to review the following controlled SOP:

SOP number: {{document.number}}
Title: {{document.title}}
Review round: {{review.round_number}}
Assignment date: {{review.assignment_date}}
Review deadline: {{review.due_date}}

Open the controlled SharePoint document: {{document.sharepoint_url}}

{{assignment.instructions}}

This message does not complete your review. Submit feedback through the process your supervisor provided.
"""

    op.bulk_insert(
        sa.table(
            "email_templates",
            sa.column("code", sa.Text),
            sa.column("display_name", sa.Text),
            sa.column("description", sa.Text),
            sa.column("module_code", sa.Text),
            sa.column("created_by", sa.Text),
            sa.column("updated_by", sa.Text),
            schema=NOTIFICATIONS,
        ),
        [
            {
                "code": EVENT_CODE,
                "display_name": "Document Control SOP assignment notified",
                "description": "Employee assignment notice with SharePoint link.",
                "module_code": "documentControl",
                "created_by": ACTOR,
                "updated_by": ACTOR,
            }
        ],
    )
    conn = op.get_bind()
    template_id = conn.execute(
        sa.text(f"SELECT id FROM {NOTIFICATIONS}.email_templates WHERE code = :code"),
        {"code": EVENT_CODE},
    ).scalar_one()
    op.bulk_insert(
        sa.table(
            "email_template_revisions",
            sa.column("template_id", sa.Integer),
            sa.column("revision_number", sa.Integer),
            sa.column("status", sa.Text),
            sa.column("subject_template", sa.Text),
            sa.column("html_template", sa.Text),
            sa.column("text_template", sa.Text),
            sa.column("variable_schema_json", postgresql.JSONB),
            sa.column("created_by", sa.Text),
            schema=NOTIFICATIONS,
        ),
        [
            {
                "template_id": template_id,
                "revision_number": 1,
                "status": "draft",
                "subject_template": subject,
                "html_template": html,
                "text_template": text_body,
                "variable_schema_json": _context_schema(ASSIGNMENT_NOTIFY_VARS),
                "created_by": ACTOR,
            }
        ],
    )
    op.bulk_insert(
        sa.table(
            "notification_workflows",
            sa.column("code", sa.Text),
            sa.column("display_name", sa.Text),
            sa.column("event_type_code", sa.Text),
            sa.column("template_id", sa.Integer),
            sa.column("enabled", sa.Boolean),
            sa.column("created_by", sa.Text),
            sa.column("updated_by", sa.Text),
            schema=NOTIFICATIONS,
        ),
        [
            {
                "code": WORKFLOW_CODE,
                "display_name": "Document Control SOP assignment notified (employee)",
                "event_type_code": EVENT_CODE,
                "template_id": template_id,
                "enabled": False,
                "created_by": ACTOR,
                "updated_by": ACTOR,
            }
        ],
    )
    workflow_id = conn.execute(
        sa.text(f"SELECT id FROM {NOTIFICATIONS}.notification_workflows WHERE code = :code"),
        {"code": WORKFLOW_CODE},
    ).scalar_one()
    op.bulk_insert(
        sa.table(
            "workflow_recipient_rules",
            sa.column("workflow_id", sa.Integer),
            sa.column("recipient_type", sa.Text),
            sa.column("strategy_code", sa.Text),
            sa.column("strategy_config_json", postgresql.JSONB),
            schema=NOTIFICATIONS,
        ),
        [
            {
                "workflow_id": workflow_id,
                "recipient_type": "to",
                "strategy_code": "assigned_external_email",
                "strategy_config_json": {},
            }
        ],
    )


def downgrade() -> None:
    conn = op.get_bind()
    workflow_id = conn.execute(
        sa.text(f"SELECT id FROM {NOTIFICATIONS}.notification_workflows WHERE code = :code"),
        {"code": WORKFLOW_CODE},
    ).scalar()
    if workflow_id is not None:
        conn.execute(
            sa.text(
                f"DELETE FROM {NOTIFICATIONS}.workflow_recipient_rules WHERE workflow_id = :id"
            ),
            {"id": workflow_id},
        )
        conn.execute(
            sa.text(f"DELETE FROM {NOTIFICATIONS}.notification_workflows WHERE id = :id"),
            {"id": workflow_id},
        )
    template_id = conn.execute(
        sa.text(f"SELECT id FROM {NOTIFICATIONS}.email_templates WHERE code = :code"),
        {"code": EVENT_CODE},
    ).scalar()
    if template_id is not None:
        conn.execute(
            sa.text(
                f"DELETE FROM {NOTIFICATIONS}.email_template_revisions WHERE template_id = :id"
            ),
            {"id": template_id},
        )
        conn.execute(
            sa.text(f"DELETE FROM {NOTIFICATIONS}.email_templates WHERE id = :id"),
            {"id": template_id},
        )
    conn.execute(
        sa.text(f"DELETE FROM {NOTIFICATIONS}.notification_event_types WHERE code = :code"),
        {"code": EVENT_CODE},
    )

    op.drop_index(
        "ix_review_employee_assignments_notification_status",
        table_name=ASSIGNMENTS,
        schema=DOCUMENTS,
    )
    op.drop_constraint(
        "ck_review_employee_assignments_notification_status",
        ASSIGNMENTS,
        schema=DOCUMENTS,
        type_="check",
    )
    op.drop_column(ASSIGNMENTS, "notification_error", schema=DOCUMENTS)
    op.drop_column(ASSIGNMENTS, "notified_at", schema=DOCUMENTS)
    op.drop_column(ASSIGNMENTS, "notified_email", schema=DOCUMENTS)
    op.drop_column(ASSIGNMENTS, "notification_status", schema=DOCUMENTS)

    op.drop_index("ix_review_employees_email", table_name=EMPLOYEES, schema=DOCUMENTS)
    op.drop_constraint("ck_review_employees_email_origin_pair", EMPLOYEES, schema=DOCUMENTS, type_="check")
    op.drop_constraint("ck_review_employees_email_origin", EMPLOYEES, schema=DOCUMENTS, type_="check")
    op.drop_constraint("ck_review_employees_email_len", EMPLOYEES, schema=DOCUMENTS, type_="check")
    op.drop_column(EMPLOYEES, "email_origin", schema=DOCUMENTS)
    op.drop_column(EMPLOYEES, "email", schema=DOCUMENTS)
