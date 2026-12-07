# DOCCTRL_001 — Document Control Discovery

**Status:** Read-only discovery. No application code, schema, migrations, configuration, database connections, or OperatorHub changes were made to produce this report.  
**Target repository:** Operations Platform (`operations-platform`)  
**Related system inspected (read-only):** OperatorHub / OpsExam (`opsexam`) SOP Management  
**Assessment date:** 2026-12-07  

Findings are labeled:

| Label | Meaning |
| --- | --- |
| CONFIRMED | Present in repository source and used as described |
| PARTIAL | Structure exists, but does not fully implement the capability |
| NOT IMPLEMENTED | No supporting code or schema found |
| INFERRED | Reasonable recommendation from existing patterns; not yet built |

---

## 1. Executive summary

Operations Platform is ready to host a **centralized Document Control module** as a first-class domain (alongside Quality and Safety). The platform already provides session auth, permission-gated modules, register-style CRUD, transactional audit logging, Resend-backed Email Management, PDF/Excel report exports, and Docker Compose DEV/PROD deployment. **Prisma is not used here** — persistence is **SQLAlchemy 2 + Alembic** on host-managed PostgreSQL.

OperatorHub (`opsexam`) already runs a production-shaped **SOP document-control** stack: catalog (`Sop`), append-only review cycles (`SopReview` / `SopReviewAction`), compliance scheduling, dashboard KPIs, and on-demand PDFs, with SharePoint as the controlled-file system of record. That design is the best **conceptual** reference for Ops Platform Document Control. It must **not** be modified, dual-written, or depended on as a shared library.

**Recommended posture**

1. Build Document Control **natively** in Operations Platform (schema, API, UI, permissions, notifications).  
2. Reuse OperatorHub **domain patterns** (FSM, anniversary schedule, one-open-cycle, PDF-on-demand, revision-at-sign-off).  
3. **Link out** to OperatorHub SOP Management for live SOP work until an explicit migration program exists.  
4. Introduce an **org-wide department catalog** that also unlocks the existing notifications `department` recipient stub.  
5. Prefer **external controlled-file links** (SharePoint URL) for v1; do not expand Postgres BLOB storage as the long-term file strategy.

---

## 2. Platform inspection findings

### 2.1 Authentication and permissions — CONFIRMED

| Concern | Finding |
| --- | --- |
| Auth model | Local email/password accounts; opaque HttpOnly session cookie; SHA-256 of token in `core.sessions` |
| Session files | `apps/api/app/auth/sessions.py`; cookie `__Host-op_session` / `op_session` |
| CSRF | Unsafe methods require `X-Requested-With: operations-platform` |
| Authz style | Code checks **permissions**, never role names |
| Permission catalog | `apps/api/app/core/permissions.py` (`Permission` StrEnum); web mirror `apps/web/src/lib/permissions.ts` |
| Naming | `<group>.<action>` (e.g. `car.approve`, `psm.verifyClosure`); `edit` does **not** imply `view` |
| DI helpers | `require_permission` / `require_any_permission` / `require_all_permissions` in `apps/api/app/core/authorization.py` |
| Standard roles | `ADMIN`, `QUALITY_*`, `SAFETY_*`, `PSM_ADMIN`, `CONTRIBUTOR`, `VIEWER` in `apps/api/app/auth/roles.py` |
| Admin UI | `/admin/roles` → `apps/web/src/features/admin/roles-page.tsx` |
| Document Control perms | **NOT IMPLEMENTED** |

Reserved but unused permission groups already exist (`attachments.*`, `comments.*`, `safetyAction.*`, `safetyInvestigation.*`) — useful precedent for seeding ahead of endpoints.

**Implication for Document Control:** add a `documentControl.*` (or `docCtrl.*`) permission group, seed via Alembic, mirror in the web catalog, and gate nav + API the same way CAR/PSM do.

### 2.2 PostgreSQL / data models — CONFIRMED (SQLAlchemy, not Prisma)

| Concern | Finding |
| --- | --- |
| ORM | SQLAlchemy 2 |
| Migrations | Alembic under `apps/api/alembic/versions/` (`YYYY_MM_DD_HHMM-NNNN_*.py`) |
| Managed schemas | `core`, `quality`, `safety`, `notifications` (`MANAGED_SCHEMAS` in `apps/api/app/db/base.py`) |
| Prisma | **Not present** in Operations Platform (OperatorHub uses Prisma) |
| PK patterns | `BigInteger` + `Identity()` for registers; `Uuid` for users / some notification rows |
| Concurrency | Optimistic `version` integer on register entities |
| Soft delete | Not global; prefer void / archive / inactive flags |
| Audit | Same-transaction `core.audit_events` via `apps/api/app/audit/recorder.py` |

**Register analogues (best patterns to copy):**

| Domain | Model / schema | UI |
| --- | --- | --- |
| CAR | `quality.cars` | `/quality/cars/register` |
| Quality cost | `quality.cost_records` | `/quality/cost/register` |
| Incidents | `safety.incident_records` | incident register feature |
| PSM | `safety.psm_*` | Command Center / actions |

**Org / department today**

| Source | Scope | Notes |
| --- | --- | --- |
| CAR `DEPARTMENTS` | Hard-coded dict in `apps/api/app/quality/car/reference.py` | Free-text/code on CAR; not a shared FK |
| `safety.areas` | Safety reporting areas | `process_unit` \| `support` \| `organization` |
| `safety.psm_departments` | PSM-only named references | Active flag + display order |
| Notifications `department` strategy | Stub | “Platform has no org-wide departments yet” (`recipients.py`) |

**File storage:** only mature binary pattern is PSM evidence BLOBs in Postgres (~10 MB). Platform `attachments.*` permissions are reserved; no shared attachment service. README already flags BLOB storage as a limitation.

### 2.3 Email Management and Resend — CONFIRMED

| Piece | Path / behavior |
| --- | --- |
| Admin UI | `/admin/email/*` → `apps/web/src/features/notifications/` |
| API | `apps/api/app/notifications/` |
| Provider | Resend HTTP (`providers/resend.py`); key `RESEND_API_KEY` |
| Pattern | Domain publishes event in same DB transaction → outbox → worker → Resend |
| Worker | `python -m app.notifications.worker process` (host cron / manual; not Compose-managed) |
| Modes | `disabled` / `redirect` / `live` via `EMAIL_*` |
| DEV default | Provider off; events may still write |
| Event registry | `apps/api/app/notifications/registry.py` — PSM, incident, observation, future `permit.*`, test |
| Document Control events | **NOT IMPLEMENTED** |
| Legacy path | PSM SMTP still exists in parallel |

### 2.4 Audit logging — CONFIRMED

- Model: `AuditEvent` → `core.audit_events`  
- Writer: `record_changes` / `AuditChange`  
- Actions: `create` \| `update` \| `delete`  
- Written in the **same transaction** as the business change  
- Admin UI: `/system/audit` (`audit.view`)  
- Entity keys use dotted / path-like types (e.g. `incident-records/<id>`)

Document Control should audit register mutations, review transitions, schedule changes, archive/restore, and PDF exports (same pattern as `core.report_export`).

### 2.5 Navigation and UI — CONFIRMED

| Concern | Finding |
| --- | --- |
| Nav source | `apps/web/src/config/navigation.ts` |
| Shell | `AppShell` / sidebar / header |
| Placeholders | Mechanical Integrity, Environmental, Procurement, Sales (`not-configured`) |
| Document Control nav | **NOT IMPLEMENTED** |
| Feature layout | Thin `app/.../page.tsx` + `features/<domain>/...` |
| Reusable UI | `DataTable`, `StatusBadge`, `PageHeader`, `FilterBar`, `MetricCard`, `Panel`, `ExportMenu`, dialogs, charts |
| Auth gate in nav | `requires: { all?, any? }` via `meets()` |

Closest UI templates: CAR register + PSM Command Center / actions + notifications admin.

### 2.6 Background scheduling — PARTIAL

| Capability | Status |
| --- | --- |
| Celery / APScheduler / in-process beat | **NOT IMPLEMENTED** |
| Notification outbox worker | CLI + optional FastAPI `BackgroundTasks` drain |
| PSM SMTP remind/deliver | CLI + request-path background tasks |
| Compose-managed job runner | **NOT IMPLEMENTED** |
| OperatorHub review reminders | Also **NOT IMPLEMENTED** (compliance computed on read) |

Document Control can ship v1 with **read-time compliance buckets** (OperatorHub pattern) and add reminder emails later via the existing outbox worker + host cron.

### 2.7 DEV / PROD configuration — CONFIRMED

| Item | Notes |
| --- | --- |
| Compose | `compose.yml` — `api` + `web`; Postgres host-managed |
| Env template | `.env.example` (do not commit `.env`) |
| Settings | `apps/api/app/core/config.py` — `ENVIRONMENT` ∈ development \| test \| production |
| Deploy | `docs/deploy-ubuntu.md` — pull → build/up → `alembic upgrade head` → readiness |
| New schema | DBA create + grant **before** migrate (Alembic does not reliably own schema creation) |
| Email in prod | Incomplete live config → readiness **503** |

---

## 3. OperatorHub SOP Management — reusable patterns

**Product identity:** Repo/package `opsexam`; desktop product name **OperatorHub**. Stack: Next.js 16 + Prisma 6 + PostgreSQL + pdfkit + Tauri; SharePoint URL is document SoR (no Graph sync).

> Note: An older `docs/SOP_MANAGEMENT_DISCOVERY.md` in OperatorHub is partially stale. Live code now includes Dashboard, Review Tracker, schedule services, and PDF endpoints. Prefer schema + services over that older landing-page description.

### 3.1 What to reuse conceptually

| Pattern | OperatorHub implementation | Why it matters |
| --- | --- | --- |
| Catalog vs cycle | `Sop` register + append-only `SopReview` | Separates master data from review history |
| One open cycle | Partial unique index where status ≠ `COMPLETED` | Prevents parallel conflicting reviews |
| Pure FSM | `SCHEDULED` → `IN_REVIEW` ↔ `CHANGES_REQUIRED` → `READY_FOR_SIGNOFF` → (`PENDING_APPROVAL`) → `COMPLETED` | Testable workflow without DB in unit tests |
| Change actions | `SopReviewAction` OPEN/RESOLVED | Captures required document updates |
| Immutable revision at sign-off | `revisionAtSignOff` | Controlled revision evidence |
| Optional secondary approval | Snapshotted onto cycle | Critical documents without over-engineering all docs |
| Anniversary schedule | Advance prior due by frequency intervals | Preserves annual issue dates when reviews finish late |
| Dynamic compliance | `UNSCHEDULED` / `OVERDUE` / `DUE_SOON` / `CURRENT` computed on read | No stored “overdue” flag to drift |
| PDF on demand | pdfkit review-sheet / change-form / packet | No PDF blob retention |
| Permission split | `sops.view` vs `sops.manage`; dedicated `SOP_MANAGER` role | Clear admin vs reader |

### 3.2 What not to copy wholesale

- Exam / question / certification coupling  
- Tauri static-export routing and Stronghold sessions  
- Hard-coded SharePoint host allow-list as a hard dependency of the Ops Platform module  
- Catalog-quality `needsReview` vocabulary (separate concern; optional later)  
- Prisma schemas or Route Handler layout into FastAPI  
- Dual-write sync of live `Sop` / `SopReview` rows without a migration program  

### 3.3 OperatorHub gaps to design better in Ops Platform

1. **Department / document owner** — OperatorHub has plant areas, not departments or owners.  
2. **Automated reminders** — neither app has review-due email jobs today.  
3. **Finer roles** — OperatorHub collapses reviewer/approver into `sops.manage`. Ops Platform should split view / edit / review / approve / admin.  
4. **Document types beyond SOP** — centralized Document Control should cover procedures, policies, forms, work instructions, etc.  
5. **File strategy** — SharePoint-link-first is still recommended for v1; design the link fields so Graph/object storage can replace them later.

---

## 4. Recommendations

### 4.1 Document Control module architecture

**INFERRED recommendation:** first-class module under a new PostgreSQL schema `documents`, with FastAPI package `apps/api/app/documents/` and web feature `apps/web/src/features/documents/`.

```text
Browser (Next.js App Router)
  → /documents/* pages + Document Control nav
  → /api/v1/documents/* (FastAPI)
       → SQLAlchemy repositories (documents schema)
       → audit.record_changes (core.audit_events)
       → notifications.publish_notification_event (outbox)
  → Controlled file: external URL (SharePoint) opened in browser
  → Optional deep-link: OperatorHub /sop-management (until migration)
```

**Layering (match existing modules)**

| Layer | Responsibility |
| --- | --- |
| `reference.py` | Statuses, document types, frequency presets, department codes |
| `models.py` | Register, revision snapshot fields, review cycle, actions, departments |
| `repository.py` / `service.py` | Transactions, FSM, schedule advance, optimistic version |
| `router.py` | Permission-annotated endpoints |
| `reports.py` | Register + dashboard exports via shared `reports` package |
| Web `features/documents/` | Dashboard, register, review tracker, detail, schedule dialogs |

**Schema decision**

| Option | Pros | Cons |
| --- | --- | --- |
| **New `documents` schema (recommended)** | Clear ownership; matches Quality/Safety pattern; easy grants | DBA create/grant before first migrate; add to `MANAGED_SCHEMAS` |
| Reuse `core` | No new schema | Mixes platform identity with domain data |
| Reuse `quality` | Near QMS docs | Wrong home for EHS/ops procedures; couples modules |

**File strategy (v1):** store `external_url` + link status + verified metadata on the register row (OperatorHub SharePoint pattern). Do **not** use PSM BLOB tables as the controlled-document store. Optionally allow non-authoritative evidence attachments later via a shared attachments service.

**Architecture principles**

1. Permissions at every mutating endpoint.  
2. Audit every register and cycle transition in-transaction.  
3. Publish notification events in-transaction; never send email inside the request path.  
4. Compliance status is derived, not stored.  
5. Review history is append-only; schedule cache columns update only on completion (or explicit reschedule).  
6. One open review cycle per document.

---

### 4.2 Preconfigured department catalog

**Problem:** CAR has a hard-coded department list; PSM has local departments; notifications `department` strategy is a stub; OperatorHub uses plant areas instead.

**INFERRED recommendation:** introduce a **platform department catalog** owned by Document Control for v1, stored in `documents.departments`, designed so Quality/Safety/notifications can adopt it later without renaming.

**Seed catalog (align with CAR + plant reality)**

| code | name | Notes |
| --- | --- | --- |
| `quality` | Quality | Matches CAR |
| `safety` | Safety | Matches CAR |
| `environmental` | Environmental | Matches CAR; reserved nav module |
| `operations` | Operations | Matches CAR |
| `finishing` | Finishing | Matches CAR + OperatorHub plant seed |
| `reaction` | Reaction | OperatorHub plant-area analogue (production) |
| `warehouse` | Warehouse | Matches CAR |
| `logistics` | Logistics | Matches CAR |
| `maintenance` | Maintenance | Matches CAR |
| `engineering` | Engineering | Matches CAR |
| `process_safety` | Process Safety / PSM | Distinct from general Safety where needed |
| `hr` | Human Resources | Common controlled-policy owner |
| `it` | Information Technology | Policies / IT procedures |
| `other` | Other | Escape hatch |

**Model shape (mirrors `PsmDepartment` / `Area`)**

- `id`, `code` (stable unique), `name`, `description?`, `active`, `display_order`, timestamps, actors  
- Soft-deactivate only (no hard delete while documents reference it)

**Adoption path**

1. Document Control uses FK `department_id` on the register.  
2. Notification recipient strategy `department` resolves active users/emails by department membership **or**, until membership exists, department distribution emails on the department row.  
3. Later: optional `core.user_departments` (or person-department links) so `department` strategy becomes first-class across modules.  
4. Do **not** silently rewrite CAR’s free-text `department_code` in DOCCTRL_001 scope.

---

### 4.3 Document register data model

**INFERRED logical model** (SQLAlchemy/Alembic; names illustrative):

#### `documents.departments`
Preconfigured catalog (above).

#### `documents.controlled_documents` (register)

| Field | Purpose |
| --- | --- |
| `id` | BigInt identity PK |
| `document_number` | Unique business key (normalized) |
| `title` | Required for active docs |
| `document_type` | e.g. `sop`, `policy`, `procedure`, `work_instruction`, `form`, `manual`, `other` |
| `revision` | Current published revision string |
| `department_id` | FK → departments |
| `owner_user_id` / owner person fields | Document owner (gap vs OperatorHub) |
| `external_url` | Controlled file link |
| `link_status` | `unknown` \| `present` \| `missing` \| `invalid` \| `verified` \| `broken` |
| `link_verified_at` / `link_verified_by` | Manual verify |
| `review_frequency_days` | Typically 365 |
| `due_next` | Calendar date (store/treat as date, TZ-safe) |
| `last_completed_at` | Last completed controlled review |
| `requires_secondary_approval` | Config flag |
| `status` | `draft` \| `active` \| `inactive` \| `archived` |
| `archived_at` / `archived_by` / `archive_reason` | Soft archive |
| `version` | Optimistic concurrency |
| `source` / `source_key` | Import lineage |
| timestamps / actors | Platform convention |

**Optional M:N tags:** plant/process areas (reuse or reference `safety.areas` later) — not required for v1 if department ownership is enough.

#### `documents.document_reviews` (cycle)

Mirror OperatorHub `SopReview`:

- `document_id`, `status`, `assigned_reviewer_user_id`, `due_date`  
- `started_at`, `frequency_days_snapshot`, `outcome`  
- `reviewer_notes`, `revision_at_sign_off`, `revision_verified`  
- `signed_off_by` / `at`, `requires_secondary_approval` snapshot  
- `secondary_approver` / `at`, `completed_at`  
- Partial unique: one non-completed cycle per document  

#### `documents.document_review_actions`

- `review_id`, `description`, `status` (`open`/`resolved`), resolution notes, actors/timestamps  

#### Derived compliance (not stored)

| Status | Rule (`America/Chicago` calendar date) |
| --- | --- |
| `unscheduled` | `due_next` null |
| `overdue` | days until due &lt; 0 |
| `due_soon` | 0 ≤ days ≤ 30 (configurable) |
| `current` | days &gt; threshold |

**Numbering:** prefer human document numbers already used on site (SOP `100.x.y`, policies, forms). Normalize for uniqueness; do not force CAR-style `Q-YYYY-NNN` unless business requests it.

---

### 4.4 Review lifecycle integration

**Recommended FSM** (aligned with OperatorHub, expressed in Ops Platform lowercase style):

```text
scheduled
  → in_review
      ↔ changes_required
  → ready_for_signoff
  → pending_approval   (only if requires_secondary_approval)
  → completed
```

| Command | Permission (proposed) | Notes |
| --- | --- | --- |
| Create / schedule cycle | `documentControl.manageReviews` | Does not auto-create on read |
| Start | same | scheduled → in_review |
| Add / resolve change action | same | forces changes_required while open actions exist |
| Prepare sign-off | same | blocked if open actions |
| Sign-off | `documentControl.review` (or manage) | Must acknowledge revision; capture immutable revision |
| Secondary approve | `documentControl.approve` | Different user from sign-off |
| Reassign reviewer | `documentControl.manageReviews` | Status unchanged |
| Complete → advance schedule | system rule | Anniversary-preserving next due |

**On completion**

1. Set `outcome` = `no_change` \| `changes_completed`.  
2. Update register `last_completed_at` and `due_next` via anniversary algorithm.  
3. Optionally sync register `revision` if sign-off revision differs (explicit business rule — decide in build package).  
4. Audit cycle + register.  
5. Publish notification events (`documentControl.review.completed`, etc.).

**Do not conflate**

| Concept | Meaning |
| --- | --- |
| Catalog quality | Missing title/URL/department (optional later) |
| Compliance | Overdue / due soon / current / unscheduled |
| Workflow | Open `document_reviews.status` |

**Integration with My Assignments:** surface open reviews assigned to the current user alongside CAR/PSM items (`assignments.viewOwn`) in a later package.

---

### 4.5 Automated notification design

**Reuse:** shared notifications platform (registry → publish → outbox → Resend worker → Email Management UI).

**Proposed event types** (register in `notifications/registry.py` + seed migration; workflows start **disabled** by convention):

| Event code | Trigger |
| --- | --- |
| `documentControl.review.assigned` | Reviewer assigned / reassigned |
| `documentControl.review.due_soon` | Scheduler/worker: due within N days |
| `documentControl.review.overdue` | Scheduler/worker: past due |
| `documentControl.review.changes_required` | Change action opened |
| `documentControl.signoff.ready` | Entered ready_for_signoff |
| `documentControl.approval.requested` | Entered pending_approval |
| `documentControl.review.completed` | Cycle completed |
| `documentControl.document.archived` | Archive |

**Variables (beyond common set):**  
`document.number`, `document.title`, `document.revision`, `document.department`, `document.url`, `review.due_date`, `review.status`, `review.assignee_name`, `review.url`.

**Recipient strategies**

| Strategy | Use |
| --- | --- |
| `assigned_user` | Reviewer |
| `entity_owner` | Document owner |
| `specific_role` | Document Control managers |
| `department` | After department catalog + emails/membership exist |
| `distribution_group` | Fixed QMS distribution lists |

**Scheduling for due/overdue mail**

1. **v1 (minimal):** no cron; users rely on dashboard buckets (OperatorHub parity).  
2. **v1.1 (recommended bound):** host cron runs a Document Control reminder CLI that publishes `due_soon` / `overdue` events into the existing outbox (same ops model as `notifications.worker`).  
3. Do not add Celery in this initiative unless the platform adopts a general job runner.

**DEV vs PROD:** keep `EMAIL_DELIVERY_MODE=redirect` in non-prod; never require live Resend for Document Control feature completeness.

---

### 4.6 OperatorHub integration strategy

**Constraint:** Do not modify OperatorHub.

| Phase | Strategy | Detail |
| --- | --- | --- |
| **Now (DOCCTRL)** | Link-out | Ops Platform Document Control UI includes an external link card/button to OperatorHub `/sop-management` (and `/sops`) for users who still manage SOPs there |
| **Build** | Shared concepts only | Port FSM, schedule math, register fields, PDF-on-demand ideas into Ops Platform models — no Prisma import, no shared DB |
| **Avoid** | Dual-write / live sync | Catalog + cycles + exam links make partial sync risky |
| **Later (optional program)** | Migration | Export SOP register + completed reviews → import into `documents.*`; freeze or read-only OperatorHub SOP control; keep exam↔SOP links in OperatorHub or remap by document number |

**SOP-specific note:** Until migration, treat OperatorHub as **system of record for SOP controlled reviews**. Ops Platform Document Control can still onboard **non-SOP** controlled documents immediately, or mirror SOP metadata read-only via one-time import without ongoing sync.

**Auth:** separate accounts today (no SSO bridge). Deep links open OperatorHub; do not attempt session federation in DOCCTRL_001 scope.

---

### 4.7 Bounded development packages

Suggested delivery slices. Each package should be independently reviewable, migratable, and releasable.

| ID | Package | Scope | Out of scope |
| --- | --- | --- | --- |
| **DOCCTRL-010** | Foundations | Permissions + web mirror; `documents` schema DBA notes; Alembic seed departments; empty router/nav shell `status: in-development`; standard roles grants (`DOCUMENT_CONTROL_ADMIN` / `_USER` or extend QUALITY/SAFETY) | Reviews, files, email |
| **DOCCTRL-020** | Department catalog admin | CRUD/deactivate departments; reference API for pickers | User–department membership |
| **DOCCTRL-030** | Document register | Models + API + register UI (create/edit/archive/restore/filter); audit; optimistic version; link verify | Review cycles |
| **DOCCTRL-040** | Review lifecycle | `document_reviews` + actions + FSM + one-open-cycle constraint + detail UI | Reminders, PDF, dashboard charts |
| **DOCCTRL-050** | Schedule & dashboard | Pure schedule evaluator; compliance API; KPI cards + overdue/due-soon tables; anniversary advance on completion | Email scheduler |
| **DOCCTRL-060** | PDF & exports | On-demand review-sheet / change-form / packet (reportlab or dedicated generator); register xlsx/pdf via reports catalog | Stored PDF blobs |
| **DOCCTRL-070** | Notifications | Event registry + publish hooks + default disabled workflows + templates | Live prod send without Email Admin enablement |
| **DOCCTRL-080** | Reminder worker | CLI to emit due_soon/overdue; document cron in deploy notes | Celery platform |
| **DOCCTRL-090** | OperatorHub bridge | Deep-link UX + optional one-time SOP import mapping by document number | Dual-write; OperatorHub code changes |
| **DOCCTRL-100** | Assignments & polish | My Assignments integration; secondary-approval role split hardening; import tooling; prod runbook | Full SharePoint Graph sync |

**Suggested first vertical slice for a usable MVP:** DOCCTRL-010 → 020 → 030 → 040 → 050 (register + reviews + dashboard), then 060/070.

---

## 5. Proposed permissions and roles

### 5.1 Permission group (proposed)

| Permission | Intent |
| --- | --- |
| `documentControl.view` | See module, register, dashboard, PDFs |
| `documentControl.create` | Create register rows |
| `documentControl.edit` | Edit metadata / links / schedule fields |
| `documentControl.archive` | Archive / restore |
| `documentControl.manageReviews` | Create cycles, reassign, administer workflow |
| `documentControl.review` | Act as assigned reviewer / sign-off |
| `documentControl.approve` | Secondary approval |
| `documentControl.export` | Reports / PDF download |
| `documentControl.admin` | Department catalog + module settings |
| `documentControl.import` | Bulk import |

Keep `attachments.*` / `comments.*` for a future shared layer rather than inventing parallel names immediately.

### 5.2 Standard roles (proposed)

| Role code | Grant summary |
| --- | --- |
| `DOCUMENT_CONTROL_ADMIN` | All `documentControl.*` + `notifications.view` |
| `DOCUMENT_CONTROL_USER` | view / create / edit / manageReviews / review / export (no approve/admin unless needed) |
| Extend `QUALITY_ADMIN` / `SAFETY_ADMIN` | Optional view or admin overlap for QMS/EHS docs |
| `VIEWER` | `documentControl.view` only |

---

## 6. Proposed navigation

Add under **Modules** (between Safety and Environmental, or after Quality):

```text
Document Control  (in-development)
  Overview / Dashboard
  Document Register
  Review Tracker
  Departments          (documentControl.admin)
  Reports
```

External: “Open OperatorHub SOP Management” link (new tab) for bridge period.

---

## 7. DEV / PROD checklist for this module

| Step | DEV | PROD |
| --- | --- | --- |
| DBA create schema `documents` + grants | Local/Docker host PG | Before `alembic upgrade` |
| Add `documents` to `MANAGED_SCHEMAS` | Yes | Yes |
| Seed permissions + departments | Migration | Migration |
| Email events | Registry + disabled workflows | Enable via Email Management when ready |
| Reminder CLI | Manual invoke | Host cron (document in release notes) |
| OperatorHub link URL | Config / env non-secret public URL | Same |
| Secrets | No new secrets beyond existing Resend | No Document Control-specific secrets if link-only files |

---

## 8. Risks and open decisions

| # | Item | Recommendation |
| --- | --- | --- |
| 1 | Prisma vs SQLAlchemy confusion | Document Control uses **SQLAlchemy/Alembic only** |
| 2 | Controlled file storage | External URL v1; plan object storage later |
| 3 | SOP SoR during coexistence | OperatorHub until migration; avoid dual-write |
| 4 | Department membership for email | Start with department distribution emails; add user membership later |
| 5 | Timezone / date storage | Treat due dates as calendar dates; evaluate in `America/Chicago` (OperatorHub lesson) |
| 6 | Revision sync on sign-off | Decide explicitly in DOCCTRL-040 |
| 7 | Frequency quirks (365 vs 356, multi-year spans) | Import validation + anniversary preserve; do not “fix” historical due dates on read |
| 8 | Secondary approval actors | Prefer distinct `documentControl.approve` permission |
| 9 | Scheduling platform gap | Read-time compliance first; cron CLI for mail |
| 10 | Scope creep into exam linkage | Stay out of OperatorHub exam/SOP question graphs |

---

## 9. Evidence index (key paths)

### Operations Platform

| Area | Paths |
| --- | --- |
| Permissions | `apps/api/app/core/permissions.py`, `apps/web/src/lib/permissions.ts` |
| Authz | `apps/api/app/core/authorization.py`, `apps/api/app/auth/*` |
| DB base / schemas | `apps/api/app/db/base.py`, `apps/api/alembic/` |
| Audit | `apps/api/app/audit/` |
| Notifications / Resend | `apps/api/app/notifications/` |
| Nav / UI | `apps/web/src/config/navigation.ts`, `apps/web/src/components/common/` |
| CAR departments | `apps/api/app/quality/car/reference.py` |
| Reports / PDF | `apps/api/app/reports/pdf.py`, `reports/router.py` |
| Deploy / env | `docs/deploy-ubuntu.md`, `.env.example`, `compose.yml` |
| Architecture | `architecture-overview/APPLICATION-ARCHITECTURE-OVERVIEW.md` |

### OperatorHub (read-only)

| Area | Paths |
| --- | --- |
| Prisma models | `opsexam/prisma/schema.prisma` (`Sop`, `SopReview`, `SopReviewAction`, `PlantArea`) |
| Review FSM | `opsexam/lib/sops/review-workflow.ts` |
| Schedule | `opsexam/lib/sops/review-schedule.ts`, `lib/api/sop-review-schedule-service.ts` |
| PDF | `opsexam/lib/sops/review-pdf.ts` |
| UI | `opsexam/app/(app)/sop-management/**` |
| Prior discovery | `opsexam/docs/SOP_MANAGEMENT_DISCOVERY.md` (partially stale), `opsexam/SOP_MANAGEMENT_REVIEW_DATA_DISCOVERY.md` |

---

## 10. Verdict

Operations Platform has the **platform primitives** needed for centralized Document Control (authz, registers, audit, email, PDF reports, modular nav). It lacks the **document domain** itself, an **org-wide department catalog**, a **shared file service**, and a **Compose-managed scheduler**.

OperatorHub already proves the **review + schedule + dashboard + PDF** product shape for SOPs. The correct approach is to **reimplement those domain patterns** inside Operations Platform, **link out** to OperatorHub for current SOP operations, and deliver the work in the bounded packages above—starting with foundations, departments, register, review lifecycle, and compliance dashboard.
