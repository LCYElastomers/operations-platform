# Architecture Inventory

Repository: operations-platform  
Assessment date: 2026-11-11  
Branch: main  
Commit: bc69037b8029508b84eb7741ebaa8449f620a23f  

Supporting inventory for `APPLICATION-ARCHITECTURE-OVERVIEW.md`. Status values: **Confirmed**, **Inferred**, **External**, **Unknown**.

---

## Component Inventory

| ID | Component | Type | Technology | Purpose | Runs On | Data Store | Communicates With | Status |
|----|-----------|------|------------|---------|---------|------------|-------------------|--------|
| ARCH-001 | Web frontend | Presentation | Next.js 16 / React 19 / TypeScript | Browser UI for operations modules | Docker `web` / Node 24 | Browser prefs only | API via `/api` rewrite; users | Confirmed |
| ARCH-002 | API backend | Application service | FastAPI / Uvicorn / Python 3.13 | Business logic, authz, persistence, reports, ingestion | Docker `api` | PostgreSQL | Web, connectors, DB, email providers | Confirmed |
| ARCH-003 | Platform database | Data store | PostgreSQL (host-managed) | System of record | Ubuntu/host OS (typical) | PostgreSQL files | API, workers, Alembic | Confirmed / External |
| ARCH-004 | Compose stack | Runtime packaging | Docker Compose | Runs web + API on private bridge network | Application host | N/A | Host ports 127.0.0.1; host Postgres | Confirmed |
| ARCH-005 | Reverse proxy | Edge / TLS | Nginx (documented) | Public HTTPS entry to localhost services | Application host | N/A | Browsers, connector, web, API | External |
| ARCH-006 | Access finishing sync | Integration agent | Python / pyodbc / HTTPS | Reconcile Access finishing averages into API | Windows host | Access source; local logs/locks | Access ODBC; ingestion API | Confirmed |
| ARCH-007 | Microsoft Access source | External source system | Access `.accdb` + `qryFINISHING-AVG` | Upstream finishing measurement averages | Windows / file share | Access file | Connector (read-only) | Confirmed / External |
| ARCH-008 | Auth & session subsystem | Identity | FastAPI auth package + PostgreSQL | Local accounts, sessions, password links | API process | `core` schema | Web login UI; admin UI | Confirmed |
| ARCH-009 | RBAC administration | Identity / admin | Roles & permissions in DB + admin UI/API | Manage users, roles, permissions | API + web | `core` schema | Administrators | Confirmed |
| ARCH-010 | Quality moisture module | Business domain | FastAPI + Next.js features | Moisture analysis dashboards and reads | API + web | `quality` / fixtures | Users; ingestion data | Confirmed |
| ARCH-011 | Quality cost module | Business domain | FastAPI + Next.js features | Cost of quality / COPQ records and views | API + web | `quality` | Users; reports | Confirmed |
| ARCH-012 | Quality CAR module | Business domain | FastAPI + Next.js features | Corrective Action Reports lifecycle | API + web | `quality` | Users; assignments; reports | Confirmed |
| ARCH-013 | Safety incidents / records | Business domain | FastAPI + Next.js features | Incident & near-miss entry and metrics | API + web | `safety` | Users; reports | Confirmed |
| ARCH-014 | Safety observations | Business domain | FastAPI + Next.js features | Observation capture and dashboards | API + web | `safety` | Users; reports | Confirmed |
| ARCH-015 | Safety performance | Business domain | FastAPI + Next.js features | Worked hours / performance dashboard | API + web | `safety` | Users; TRIR; reports | Confirmed |
| ARCH-016 | Safety TRIR | Business domain | FastAPI + Next.js features | TRIR experience and calculations | API + web | `safety` | Users; performance data; reports | Confirmed |
| ARCH-017 | Process Safety Management | Business domain | FastAPI + Next.js features | PHA studies, recommendations, actions, PSM reports | API + web | `safety` | Users; SMTP/shared notifications; reports | Confirmed |
| ARCH-018 | Assignments | Cross-cutting feature | FastAPI + Next.js | “My work” across open quality items | API + web | Domain tables | Authenticated users | Confirmed |
| ARCH-019 | Reports engine | Reporting | ReportLab / openpyxl via FastAPI | PDF and Excel exports | API | Reads domain data | Web export UI | Confirmed |
| ARCH-020 | Application audit recorder | Audit | PostgreSQL-backed events | Record significant actions for admin review | API | `core.audit_events` | Admin audit UI | Confirmed |
| ARCH-021 | Shared notifications platform | Messaging | Outbox + Resend provider | Event-driven email administration and delivery | API + worker | `notifications` schema | Resend; admin UI | Confirmed |
| ARCH-022 | PSM SMTP mailer | Messaging | SMTP via stdlib | Legacy/alternate PSM notification delivery | API / CLI | `safety` PSM outbox | SMTP relay | Confirmed |
| ARCH-023 | Machine ingestion API | Integration endpoint | FastAPI ingestion routes | Accept connector finishing batches | API | `quality` + ingestion audit | Connectors | Confirmed |
| ARCH-024 | Alembic migrations | Data evolution | Alembic | Apply schema revisions | API container / CLI | PostgreSQL | Operators during deploy | Confirmed |
| ARCH-025 | Legacy import CLIs | Data loading | Python modules + mapping JSON | Import historical spreadsheet/EHS data | Operator workstation / API host | PostgreSQL | Operators; import templates | Confirmed |
| ARCH-026 | Placeholder modules | Presentation stubs | Next.js `ModuleNotConfigured` | Reserve Mechanical Integrity, Environmental, Procurement, Sales | Web | None | Users (informational) | Confirmed |
| ARCH-027 | Health / readiness probes | Operations | HTTP endpoints + Compose healthchecks | Liveness and dependency readiness | API / web containers | DB check on ready | Orchestrator / operators | Confirmed |

---

## External Dependency Inventory

| ID | System | Direction | Protocol | Required | Notes | Status |
|----|--------|-----------|----------|----------|-------|--------|
| EXT-001 | PostgreSQL | App → DB | SQL/TCP | Yes | Host-managed; not in Compose | Confirmed |
| EXT-002 | Nginx or equivalent | Clients ↔ App | HTTPS/HTTP | Yes (prod model) | Config not in repo | External |
| EXT-003 | Microsoft Access | Connector → Access | ODBC | Partial | Moisture ingestion source only | Confirmed |
| EXT-004 | SMTP relay | App → Mail | SMTP | No | PSM path; optional | Confirmed |
| EXT-005 | Resend | Worker → SaaS | HTTPS | No | Shared notifications; optional | Confirmed |
| EXT-006 | Windows Task Scheduler | Host → Connector | OS | Partial | Documented trigger for sync | External / Confirmed design |
| EXT-007 | Corporate DNS / network | Clients ↔ Host | IP/DNS | Yes for named access | Outside repository | External |
| EXT-008 | Git remote | Dev → Server | Git | For deploy process | Used by documented pull deploy | External |

---

## Data Store Inventory

| ID | Data store | Technology | Persistence | Owned by app? | Purpose | Status |
|----|------------|------------|-------------|---------------|---------|--------|
| DATA-001 | `core` schema | PostgreSQL | Durable | Yes | Users, sessions, roles, permissions, audit, ingestion metadata | Confirmed |
| DATA-002 | `quality` schema | PostgreSQL | Durable | Yes | Moisture/finishing, cost, CARs | Confirmed |
| DATA-003 | `safety` schema | PostgreSQL | Durable | Yes | Incidents, observations, performance, TRIR, PSM | Confirmed |
| DATA-004 | `notifications` schema | PostgreSQL | Durable | Yes | Events, templates, workflows, outbox, deliveries | Confirmed |
| DATA-005 | Moisture fixtures | Files in API package | Source samples | Yes (dev) | Non-production moisture reads | Confirmed |
| DATA-006 | Access `.accdb` | Microsoft Access | Durable | No | Upstream finishing averages | External |
| DATA-007 | Browser localStorage | Web storage | Persistent prefs | Client | Display preferences | Confirmed |
| DATA-008 | Browser sessionStorage | Web storage | Session | Client | Limited UI state | Confirmed |
| DATA-009 | Connector logs/locks | Windows files | Mixed | Connector host | Ops logging and exclusivity | Confirmed |
| DATA-010 | Import templates | JSON under `apps/api/import_templates` | Source-controlled | Yes | Mapping definitions for imports | Confirmed |
| DATA-011 | Host `.env` | Environment file | Durable on host | Ops | Runtime secrets/settings | External |

---

## Communication Inventory

| ID | Source | Destination | Purpose | Protocol | Encrypted | Required | Status |
|----|--------|-------------|---------|----------|-----------|----------|--------|
| COM-001 | Browser | Web origin / proxy | UI and API calls | HTTPS (prod expectation) | Yes expected | Yes | Confirmed / External |
| COM-002 | Next.js web | FastAPI `api:8000` | `/api/*` rewrite | HTTP on Docker network | No (private) | Yes | Confirmed |
| COM-003 | FastAPI | PostgreSQL | CRUD / queries | PostgreSQL | Unknown | Yes | Confirmed |
| COM-004 | Access connector | Ingestion API | Batch submit | HTTPS REST | Yes designed | Conditional | Confirmed |
| COM-005 | Access connector | Access DB | Read query | ODBC | Unknown | Conditional | Confirmed |
| COM-006 | API / PSM tasks | SMTP | Send mail | SMTP | Conditional | No | Confirmed |
| COM-007 | Notification worker | Resend | Send mail | HTTPS | Yes | No | Confirmed |
| COM-008 | Compose healthcheck | API/web localhost | Health | HTTP | No | Yes in Compose | Confirmed |
| COM-009 | Operator | API container Alembic/CLI | Migrate / bootstrap / imports | Docker exec | Host-local | Conditional | Confirmed |

---

## Background Process Inventory

| ID | Process | Trigger | Purpose | Input | Output | Status |
|----|---------|---------|---------|-------|--------|--------|
| BG-001 | `access-finishing-sync --run-once` | Windows Task Scheduler | Reconcile finishing window | Access rows | Ingestion batch | Confirmed |
| BG-002 | `python -m app.notifications.worker process` | Scheduled/manual CLI | Drain shared email outbox | Outbox rows | Provider delivery | Confirmed |
| BG-003 | `python -m app.safety.psm.notifications remind\|deliver` | Scheduled/manual / BackgroundTasks | PSM email lifecycle | PSM outbox / due items | SMTP delivery | Confirmed |
| BG-004 | FastAPI `BackgroundTasks` (PSM) | Request path when mail enabled | Deferred SMTP deliver | Notification ids | Delivery attempt | Confirmed |
| BG-005 | Alembic `upgrade head` | Deploy procedure | Schema migration | Revision scripts | Updated schema | Confirmed |
| BG-006 | Domain legacy import modules | Operator CLI | Historical data load | Spreadsheets + mappings | DB rows | Confirmed |

---

## Deployment Artifact Inventory

| ID | Artifact | Produced by | Consumed by | Purpose | Status |
|----|----------|-------------|-------------|---------|--------|
| DEP-001 | `operations-platform/api:local` image | `apps/api/Dockerfile` + Compose | Ubuntu host Compose | Run API | Confirmed |
| DEP-002 | `operations-platform/web:local` image | `apps/web/Dockerfile` + Compose | Ubuntu host Compose | Run web UI | Confirmed |
| DEP-003 | Next.js standalone server | `npm run build` | Web runtime image | Serve UI | Confirmed |
| DEP-004 | API Python environment | `uv sync --locked` | API image / local | Runtime dependencies | Confirmed |
| DEP-005 | Alembic revision scripts | `apps/api/alembic/versions` | Migrate step | Schema evolution | Confirmed |
| DEP-006 | Host `.env` | Operators from `.env.example` | Compose / API settings | Environment config | Confirmed pattern / External values |
| DEP-007 | Connector install (venv + TOML) | Manual Windows install | Task Scheduler | Access sync agent | Confirmed |
| DEP-008 | Git repository checkout on server | `git pull` | Deploy process | Source for rebuild | Confirmed docs |

---

## Repository Identification Snapshot

| Field | Value | Status |
|-------|-------|--------|
| Repository name | operations-platform | Confirmed |
| Application name | Operations Platform | Confirmed |
| Application version | 0.1.0 | Confirmed |
| Current branch | main | Confirmed |
| Current commit | bc69037b8029508b84eb7741ebaa8449f620a23f | Confirmed |
| Primary languages | TypeScript, Python | Confirmed |
| Primary frameworks | Next.js, FastAPI | Confirmed |
| Application categories | Web application; API/service; Hybrid application; Integration service; Reporting application; Background/scheduled processing | Confirmed |
| Deployment model | Docker Compose on Ubuntu + optional Windows connector; reverse proxy expected | Confirmed / External |
| Database | PostgreSQL | Confirmed |
| Auth approach | Local accounts + cookie sessions + RBAC; connector bearer secrets | Confirmed |
| Build systems | Docker, uv, npm | Confirmed |
| In-repo CI/CD | None found | Confirmed |
