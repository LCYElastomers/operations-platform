# Document Control review reminders (DOCCTRL-080)

Automated due-date reminders publish into the shared notification outbox.
Delivery uses the existing Resend worker — the reminder CLI never calls Resend.

## Commands

```bash
# Evaluate eligibility without writes (safe in DEV)
python -m app.documents.reminders run --dry-run

# Publish eligible reminder events (workflows must be enabled + templates published)
python -m app.documents.reminders run

# Optional calendar override (tests)
python -m app.documents.reminders run --dry-run --today 2028-12-01
```

Drain the outbox separately:

```bash
python -m app.notifications.worker process --limit 50
```

## Future host cron (do not install in DOCCTRL-080)

Example daily job after deploy (America/Chicago calendar is applied inside the CLI):

```bash
cd /path/to/operations-platform
docker compose exec -T api python -m app.documents.reminders run
docker compose exec -T api python -m app.notifications.worker process --limit 100
```

Keep reminder workflows **disabled** until Email Management templates are published
and recipients are configured. Configure overdue cadence on the
`document_control.review.overdue` workflow (`schedule_config_json.overdue_interval_days`,
default 7).

## Milestones

| Milestone | Event code |
|-----------|------------|
| 60 days before due | `document_control.review.due_in_60_days` |
| 30 days before due | `document_control.review.due_in_30_days` |
| 7 days before due | `document_control.review.due_in_7_days` |
| Overdue (recurring) | `document_control.review.overdue` |

Idempotency key shape: `event:documentId:dueDate:mN` or `...:overdue:pN`.
