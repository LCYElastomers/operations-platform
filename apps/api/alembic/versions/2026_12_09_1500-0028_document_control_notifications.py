"""document control notification events

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-09 15:00:00

DOCCTRL-070: additive seed only. Registers Document Control notification event
types, draft email templates, and disabled workflows with recipient rules.
Event/workflow/template codes use lowercase ``document_control.*`` to satisfy
``ck_notification_*_code`` (``^[a-z][a-z0-9_.]{1,99}$``); module_code remains
``documentControl``. Does not enable delivery, publish templates, or change
Safety/Quality/PSM notification behavior or business data.
"""

# Migration SQL is built from frozen constants only.
# ruff: noqa: S608, E501

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0028"
down_revision: str | Sequence[str] | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOTIFICATIONS = "notifications"
ACTOR = "migration-0028"

DOCCTRL_VARIABLES: tuple[str, ...] = (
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
)

# (code, display_name, module_code, description, variables)
EVENT_TYPE_SEEDS: tuple[tuple[str, str, str, str, tuple[str, ...]], ...] = (
    (
        "document_control.review.assigned",
        "Document Control review assigned",
        "documentControl",
        "A reviewer was assigned to a controlled-document review.",
        DOCCTRL_VARIABLES,
    ),
    (
        "document_control.review.reassigned",
        "Document Control review reassigned",
        "documentControl",
        "The assigned reviewer for a controlled-document review changed.",
        DOCCTRL_VARIABLES,
    ),
    (
        "document_control.review.changes_required",
        "Document Control changes required",
        "documentControl",
        "A required change was recorded on a controlled-document review.",
        DOCCTRL_VARIABLES,
    ),
    (
        "document_control.review.ready_for_signoff",
        "Document Control ready for sign-off",
        "documentControl",
        "All required changes were resolved and the review is ready for sign-off.",
        DOCCTRL_VARIABLES,
    ),
    (
        "document_control.review.approval_requested",
        "Document Control approval requested",
        "documentControl",
        "Secondary approval is required to complete a controlled-document review.",
        DOCCTRL_VARIABLES,
    ),
    (
        "document_control.review.completed",
        "Document Control review completed",
        "documentControl",
        "A controlled-document review was formally completed.",
        DOCCTRL_VARIABLES,
    ),
    (
        "document_control.document.archived",
        "Document Control document archived",
        "documentControl",
        "A controlled document was archived.",
        DOCCTRL_VARIABLES,
    ),
)

# (event_code, template_display_name, subject, html, text, workflow_code,
#  workflow_display_name, strategy_code, strategy_config)
WORKFLOW_SEEDS: tuple[
    tuple[str, str, str, str, str, str, str, str, dict[str, Any]],
    ...,
] = (
    (
        "document_control.review.assigned",
        "Document Control review assigned",
        "SOP Review Assigned: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p>You've been assigned to review <strong>{{document.number}}</strong>, {{document.title}}.</p>
<p>Department: {{document.department}}<br/>
Type: {{document.type}}<br/>
Review due: {{review.due_date}}<br/>
Status: {{review.status}}</p>
<p><a href="{{review.url}}">Open the review</a> in Operations Platform to record findings and complete sign-off.</p>
""",
        """\
Hello {{recipient.name}},

You've been assigned to review {{document.number}}, {{document.title}}.

Department: {{document.department}}
Type: {{document.type}}
Review due: {{review.due_date}}
Status: {{review.status}}

Open the review: {{review.url}}
""",
        "document_control.review.assigned.reviewer",
        "Document Control review assigned (reviewer)",
        "assigned_user",
        {},
    ),
    (
        "document_control.review.reassigned",
        "Document Control review reassigned",
        "SOP Review Reassigned: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p>You are now the assigned reviewer for <strong>{{document.number}}</strong>, {{document.title}}.</p>
<p>Department: {{document.department}}<br/>
Review due: {{review.due_date}}<br/>
Status: {{review.status}}</p>
<p><a href="{{review.url}}">Open the review</a> in Operations Platform.</p>
""",
        """\
Hello {{recipient.name}},

You are now the assigned reviewer for {{document.number}}, {{document.title}}.

Department: {{document.department}}
Review due: {{review.due_date}}
Status: {{review.status}}

Open the review: {{review.url}}
""",
        "document_control.review.reassigned.reviewer",
        "Document Control review reassigned (reviewer)",
        "assigned_user",
        {},
    ),
    (
        "document_control.review.changes_required",
        "Document Control changes required",
        "Changes Required: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p>Required changes were recorded for <strong>{{document.number}}</strong>, {{document.title}}.</p>
<p>Department: {{document.department}}<br/>
Review due: {{review.due_date}}<br/>
Status: {{review.status}}</p>
<p><a href="{{review.url}}">Open the review</a> to track required changes. Detailed change notes stay in Operations Platform.</p>
""",
        """\
Hello {{recipient.name}},

Required changes were recorded for {{document.number}}, {{document.title}}.

Department: {{document.department}}
Review due: {{review.due_date}}
Status: {{review.status}}

Open the review: {{review.url}}
""",
        "document_control.review.changes_required.reviewer",
        "Document Control changes required (reviewer)",
        "assigned_user",
        {},
    ),
    (
        "document_control.review.ready_for_signoff",
        "Document Control ready for sign-off",
        "Ready for Sign-Off: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p><strong>{{document.number}}</strong>, {{document.title}} is ready for sign-off.</p>
<p>Department: {{document.department}}<br/>
Review due: {{review.due_date}}<br/>
Status: {{review.status}}</p>
<p><a href="{{review.url}}">Open the review</a> to complete sign-off.</p>
""",
        """\
Hello {{recipient.name}},

{{document.number}}, {{document.title}} is ready for sign-off.

Department: {{document.department}}
Review due: {{review.due_date}}
Status: {{review.status}}

Open the review: {{review.url}}
""",
        "document_control.review.ready_for_signoff.reviewer",
        "Document Control ready for sign-off (reviewer)",
        "assigned_user",
        {},
    ),
    (
        "document_control.review.approval_requested",
        "Document Control approval requested",
        "Approval Requested: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p>Secondary approval is required for <strong>{{document.number}}</strong>, {{document.title}}.</p>
<p>Department: {{document.department}}<br/>
Assigned reviewer: {{assigned_reviewer.name}}<br/>
Review due: {{review.due_date}}<br/>
Status: {{review.status}}</p>
<p><a href="{{review.url}}">Open the review</a> to approve.</p>
""",
        """\
Hello {{recipient.name}},

Secondary approval is required for {{document.number}}, {{document.title}}.

Department: {{document.department}}
Assigned reviewer: {{assigned_reviewer.name}}
Review due: {{review.due_date}}
Status: {{review.status}}

Open the review: {{review.url}}
""",
        "document_control.review.approval_requested.admins",
        "Document Control approval requested (administrators)",
        "specific_role",
        {"role_code": "DOCUMENT_CONTROL_ADMIN"},
    ),
    (
        "document_control.review.completed",
        "Document Control review completed",
        "Review Completed: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p>The review for <strong>{{document.number}}</strong>, {{document.title}} is complete.</p>
<p>Department: {{document.department}}<br/>
Status: {{review.status}}</p>
<p><a href="{{review.url}}">Open the review</a> in Operations Platform.</p>
""",
        """\
Hello {{recipient.name}},

The review for {{document.number}}, {{document.title}} is complete.

Department: {{document.department}}
Status: {{review.status}}

Open the review: {{review.url}}
""",
        "document_control.review.completed.reviewer",
        "Document Control review completed (reviewer)",
        "assigned_user",
        {},
    ),
    (
        "document_control.document.archived",
        "Document Control document archived",
        "Document Archived: {{document.number}}",
        """\
<p>Hello {{recipient.name}},</p>
<p><strong>{{document.number}}</strong>, {{document.title}} was archived.</p>
<p>Department: {{document.department}}<br/>
Type: {{document.type}}<br/>
Owner: {{document.owner}}</p>
<p><a href="{{entity.url}}">Open Document Control</a> in Operations Platform.</p>
""",
        """\
Hello {{recipient.name}},

{{document.number}}, {{document.title}} was archived.

Department: {{document.department}}
Type: {{document.type}}
Owner: {{document.owner}}

Open Document Control: {{entity.url}}
""",
        "document_control.document.archived.admins",
        "Document Control document archived (administrators)",
        "specific_role",
        {"role_code": "DOCUMENT_CONTROL_ADMIN"},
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
        strategy_code,
        strategy_config,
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
                    "variable_schema_json": _context_schema(DOCCTRL_VARIABLES),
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
                    "code": workflow_code,
                    "display_name": workflow_name,
                    "event_type_code": event_code,
                    "template_id": template_id,
                    "enabled": False,
                    "created_by": ACTOR,
                    "updated_by": ACTOR,
                }
            ],
        )
        workflow_id = conn.execute(
            sa.text(
                f"SELECT id FROM {NOTIFICATIONS}.notification_workflows WHERE code = :code"
            ),
            {"code": workflow_code},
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
                    "strategy_code": strategy_code,
                    "strategy_config_json": strategy_config,
                }
            ],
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
