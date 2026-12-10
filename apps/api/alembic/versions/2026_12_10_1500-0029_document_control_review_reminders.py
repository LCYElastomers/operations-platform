"""document control review reminders

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-10 15:00:00

DOCCTRL-080: additive seed only. Registers review-due reminder event types,
draft templates, and disabled workflows (including overdue interval config).
Does not enable delivery, install cron, or change Safety/Quality/PSM behavior.
"""

# Migration SQL is built from frozen constants only.
# ruff: noqa: S608, E501

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0029"
down_revision: str | Sequence[str] | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOTIFICATIONS = "notifications"
ACTOR = "migration-0029"

REMINDER_VARIABLES: tuple[str, ...] = (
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
    "review.due_date",
    "review.status",
    "review.url",
    "assigned_reviewer.name",
    "reminder.days_until",
    "reminder.milestone",
)

EVENT_TYPE_SEEDS: tuple[tuple[str, str, str, str, tuple[str, ...]], ...] = (
    (
        "document_control.review.due_in_60_days",
        "Document Control review due in 60 days",
        "documentControl",
        "Initial reminder 60 days before the controlled-document review due date.",
        REMINDER_VARIABLES,
    ),
    (
        "document_control.review.due_in_30_days",
        "Document Control review due in 30 days",
        "documentControl",
        "Follow-up reminder 30 days before the controlled-document review due date.",
        REMINDER_VARIABLES,
    ),
    (
        "document_control.review.due_in_7_days",
        "Document Control review due in 7 days",
        "documentControl",
        "Final reminder 7 days before the controlled-document review due date.",
        REMINDER_VARIABLES,
    ),
    (
        "document_control.review.overdue",
        "Document Control review overdue",
        "documentControl",
        "Recurring reminder while a controlled-document review remains overdue.",
        REMINDER_VARIABLES,
    ),
)

# Recipient rule tuples: (strategy_code, strategy_config, display_order)
_DEFAULT_RULES: tuple[tuple[str, dict[str, Any], int], ...] = (
    ("assigned_user", {}, 0),
    ("entity_owner", {}, 1),
    ("department", {"emails": []}, 2),
)

# (event_code, template_display_name, subject, html, text, workflow_code,
#  workflow_display_name, schedule_config, recipient_rules)
WORKFLOW_SEEDS: tuple[
    tuple[
        str,
        str,
        str,
        str,
        str,
        str,
        str,
        dict[str, Any] | None,
        tuple[tuple[str, dict[str, Any], int], ...],
    ],
    ...,
] = (
    (
        "document_control.review.due_in_60_days",
        "Document Control review due in 60 days",
        "SOP Review Due in 60 Days: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p>The following controlled document is approaching its scheduled review date.</p>
<p>Document: <strong>{{document.number}}</strong>, {{document.title}}<br/>
Department: {{document.department}}<br/>
Review due: {{review.due_date}}<br/>
Assigned reviewer: {{assigned_reviewer.name}}</p>
<p><a href="{{review.url}}">Open Document Control</a> to review the document and record the required sign-off.</p>
""",
        """\
Hello {{recipient.name}},

The following controlled document is approaching its scheduled review date.

Document: {{document.number}}, {{document.title}}
Department: {{document.department}}
Review due: {{review.due_date}}
Assigned reviewer: {{assigned_reviewer.name}}

Open Document Control: {{review.url}}
""",
        "document_control.review.due_in_60_days.recipients",
        "Document Control review due in 60 days",
        None,
        _DEFAULT_RULES,
    ),
    (
        "document_control.review.due_in_30_days",
        "Document Control review due in 30 days",
        "SOP Review Due in 30 Days: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p>The following controlled document is approaching its scheduled review date.</p>
<p>Document: <strong>{{document.number}}</strong>, {{document.title}}<br/>
Department: {{document.department}}<br/>
Review due: {{review.due_date}}<br/>
Assigned reviewer: {{assigned_reviewer.name}}</p>
<p><a href="{{review.url}}">Open Document Control</a> to review the document and record the required sign-off.</p>
""",
        """\
Hello {{recipient.name}},

The following controlled document is approaching its scheduled review date.

Document: {{document.number}}, {{document.title}}
Department: {{document.department}}
Review due: {{review.due_date}}
Assigned reviewer: {{assigned_reviewer.name}}

Open Document Control: {{review.url}}
""",
        "document_control.review.due_in_30_days.recipients",
        "Document Control review due in 30 days",
        None,
        _DEFAULT_RULES,
    ),
    (
        "document_control.review.due_in_7_days",
        "Document Control review due in 7 days",
        "SOP Review Due in 7 Days: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p>The following controlled document is approaching its scheduled review date.</p>
<p>Document: <strong>{{document.number}}</strong>, {{document.title}}<br/>
Department: {{document.department}}<br/>
Review due: {{review.due_date}}<br/>
Assigned reviewer: {{assigned_reviewer.name}}</p>
<p><a href="{{review.url}}">Open Document Control</a> to complete the review before the due date.</p>
""",
        """\
Hello {{recipient.name}},

The following controlled document is approaching its scheduled review date.

Document: {{document.number}}, {{document.title}}
Department: {{document.department}}
Review due: {{review.due_date}}
Assigned reviewer: {{assigned_reviewer.name}}

Open Document Control: {{review.url}}
""",
        "document_control.review.due_in_7_days.recipients",
        "Document Control review due in 7 days",
        None,
        _DEFAULT_RULES,
    ),
    (
        "document_control.review.overdue",
        "Document Control review overdue",
        "SOP Review Overdue: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p>The following controlled document is past its scheduled review date.</p>
<p>Document: <strong>{{document.number}}</strong>, {{document.title}}<br/>
Department: {{document.department}}<br/>
Review due: {{review.due_date}}<br/>
Assigned reviewer: {{assigned_reviewer.name}}</p>
<p><a href="{{review.url}}">Open Document Control</a> to complete the overdue review.</p>
""",
        """\
Hello {{recipient.name}},

The following controlled document is past its scheduled review date.

Document: {{document.number}}, {{document.title}}
Department: {{document.department}}
Review due: {{review.due_date}}
Assigned reviewer: {{assigned_reviewer.name}}

Open Document Control: {{review.url}}
""",
        "document_control.review.overdue.recipients",
        "Document Control review overdue",
        {"overdue_interval_days": 7},
        _DEFAULT_RULES,
    ),
)


def _context_schema(variables: tuple[str, ...]) -> dict[str, Any]:
    return {"variables": list(variables)}


def upgrade() -> None:
    rows = [
        {
            "code": code,
            "display_name": display_name,
            "module_code": module_code,
            "description": description,
            "context_schema_json": _context_schema(variables),
            "active": True,
        }
        for code, display_name, module_code, description, variables in EVENT_TYPE_SEEDS
    ]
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
        rows,
    )

    conn = op.get_bind()
    for (
        event_code,
        template_name,
        subject,
        html,
        text_body,
        workflow_code,
        workflow_name,
        schedule_config,
        recipient_rules,
    ) in WORKFLOW_SEEDS:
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
                    "code": event_code,
                    "display_name": template_name,
                    "description": "",
                    "module_code": "documentControl",
                    "created_by": ACTOR,
                    "updated_by": ACTOR,
                }
            ],
        )
        template_id = conn.execute(
            sa.text(
                f"SELECT id FROM {NOTIFICATIONS}.email_templates WHERE code = :code"
            ),
            {"code": event_code},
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
                    "variable_schema_json": _context_schema(REMINDER_VARIABLES),
                    "created_by": ACTOR,
                }
            ],
        )
        workflow_row: dict[str, Any] = {
            "code": workflow_code,
            "display_name": workflow_name,
            "event_type_code": event_code,
            "template_id": template_id,
            "enabled": False,
            "created_by": ACTOR,
            "updated_by": ACTOR,
        }
        columns = [
            sa.column("code", sa.Text),
            sa.column("display_name", sa.Text),
            sa.column("event_type_code", sa.Text),
            sa.column("template_id", sa.Integer),
            sa.column("enabled", sa.Boolean),
            sa.column("created_by", sa.Text),
            sa.column("updated_by", sa.Text),
        ]
        if schedule_config is not None:
            columns.append(sa.column("schedule_config_json", postgresql.JSONB))
            workflow_row["schedule_config_json"] = schedule_config
        op.bulk_insert(
            sa.table("notification_workflows", *columns, schema=NOTIFICATIONS),
            [workflow_row],
        )
        workflow_id = conn.execute(
            sa.text(
                f"SELECT id FROM {NOTIFICATIONS}.notification_workflows WHERE code = :code"
            ),
            {"code": workflow_code},
        ).scalar_one()
        rule_rows = [
            {
                "workflow_id": workflow_id,
                "recipient_type": "to",
                "strategy_code": strategy_code,
                "strategy_config_json": strategy_config,
                "display_order": display_order,
            }
            for strategy_code, strategy_config, display_order in recipient_rules
        ]
        op.bulk_insert(
            sa.table(
                "workflow_recipient_rules",
                sa.column("workflow_id", sa.Integer),
                sa.column("recipient_type", sa.Text),
                sa.column("strategy_code", sa.Text),
                sa.column("strategy_config_json", postgresql.JSONB),
                sa.column("display_order", sa.Integer),
                schema=NOTIFICATIONS,
            ),
            rule_rows,
        )


def downgrade() -> None:
    conn = op.get_bind()
    workflow_codes = [row[5] for row in WORKFLOW_SEEDS]
    event_codes = [row[0] for row in EVENT_TYPE_SEEDS]
    for code in workflow_codes:
        workflow_id = conn.execute(
            sa.text(
                f"SELECT id FROM {NOTIFICATIONS}.notification_workflows WHERE code = :code"
            ),
            {"code": code},
        ).scalar_one_or_none()
        if workflow_id is not None:
            conn.execute(
                sa.text(
                    f"DELETE FROM {NOTIFICATIONS}.workflow_recipient_rules "
                    "WHERE workflow_id = :id"
                ),
                {"id": workflow_id},
            )
            conn.execute(
                sa.text(
                    f"DELETE FROM {NOTIFICATIONS}.notification_workflows WHERE id = :id"
                ),
                {"id": workflow_id},
            )
    for code in event_codes:
        template_id = conn.execute(
            sa.text(f"SELECT id FROM {NOTIFICATIONS}.email_templates WHERE code = :code"),
            {"code": code},
        ).scalar_one_or_none()
        if template_id is not None:
            conn.execute(
                sa.text(
                    f"DELETE FROM {NOTIFICATIONS}.email_template_revisions "
                    "WHERE template_id = :id"
                ),
                {"id": template_id},
            )
            conn.execute(
                sa.text(f"DELETE FROM {NOTIFICATIONS}.email_templates WHERE id = :id"),
                {"id": template_id},
            )
    for code in event_codes:
        conn.execute(
            sa.text(
                f"DELETE FROM {NOTIFICATIONS}.notification_event_types WHERE code = :code"
            ),
            {"code": code},
        )
