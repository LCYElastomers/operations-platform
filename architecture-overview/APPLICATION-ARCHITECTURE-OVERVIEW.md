# Application Architecture Overview

# Architecture Summary

Application: Operations Platform  
Repository: operations-platform  
Application Type: Hybrid application (web application; API/service; integration service; reporting application; background/scheduled processing)  
Primary Business Purpose: Modular operations management for Quality, Safety, and related operational domains (with additional modules reserved for future use)  
Primary Users: Internal operations, quality, safety/EHS, and administrative staff (INFERRED from module design and role catalog)  
Primary Interface: Browser-based web application  
Primary Runtime: Docker Compose on a Linux (Ubuntu) host for web and API; Windows host for the Access finishing sync connector  
Primary Framework: Next.js (web) and FastAPI (API)  
Primary Database: Host-managed PostgreSQL  
Local Storage: Browser UI preferences and temporary client state only; connector logs/locks on Windows; no offline business database  
Authentication: Application-managed local accounts (email/password) with database-backed sessions and role-based permissions  
Primary Hosting/Execution Location: Ubuntu host running Docker Compose behind an expected reverse proxy (EXTERNAL / NOT VERIFIABLE for exact production host)  
Major External Systems: PostgreSQL; Microsoft Access (via Windows connector); optional SMTP relay; optional Resend email API; Nginx reverse proxy (documented expectation)  
Offline Capability: No  
Primary Network Dependencies: Internal network path from browsers to the application origin; API connectivity to PostgreSQL; outbound HTTPS from the Windows connector to the ingestion API; optional outbound email providers  
Deployment Method: Git pull on server, Docker Compose build/up, Alembic migrations (manual; no in-repo CI/CD)  
Background Processing: Notification outbox worker; PSM SMTP notification commands; Windows Task Scheduler for Access finishing sync  
Major Data Inputs: Interactive web entry; Excel/legacy imports; Access finishing measurements via connector; administrator user/role management  
Major Data Outputs: Dashboards and operational screens; PDF/Excel report exports; email notifications; audit events  
Primary Availability Dependencies: Web container, API container, PostgreSQL, reverse proxy/TLS path (EXTERNAL), identity data in the database  
Architecture Confidence: MEDIUM  
Repository Branch: main  
Repository Commit: bc69037b8029508b84eb7741ebaa8449f620a23f  
Assessment Date: 2026-11-11  

---

## Executive Summary

The Operations Platform is an internal modular operations management application. It provides browser-based dashboards and workflows for Quality (moisture analysis, cost of quality, corrective action reports) and Safety (incidents and near misses, observations, performance hours, TRIR, and process safety management). Additional modules such as Mechanical Integrity, Environmental, Procurement, and Sales appear in navigation as reserved placeholders and are not yet operational.

Users interact through a web browser. The browser talks only to the web application origin. The web tier (Next.js) forwards `/api/*` requests to a FastAPI backend. Business rules, authorization, and persistence run on the API. Primary durable data is stored in a host-managed PostgreSQL database using separate schemas for core platform concerns, quality, safety, and notifications.

A separate Windows connector reads finishing quality measurements from a Microsoft Access database over ODBC and submits them to the API’s machine ingestion endpoint. Email delivery is optional and uses either an SMTP relay (legacy Process Safety Management path) or the Resend HTTP API (shared notifications platform). Production deployment is documented as Docker Compose on Ubuntu with containers bound to localhost and an Nginx reverse proxy expected in front; the reverse proxy and production host details live outside this repository.

---

## Application Purpose and Scope

### Primary business purpose

**CONFIRMED (implementation + documentation):** Provide a modular operations platform covering Quality and Safety operational data, analytics, assignments, reporting, administration, and selective machine data ingestion.

**INFERRED:** Serve plant/operations leadership and functional specialists (quality, EHS/safety, PSM) who previously relied on spreadsheets and Access/EHS workbooks, based on legacy import templates and connector design.

### Primary users

| User type | Evidence | Status |
|-----------|----------|--------|
| Signed-in staff with platform accounts | Local email/password auth; Administration users/roles | CONFIRMED |
| Administrators managing users, roles, audit, email | Admin UI and `/admin` API | CONFIRMED |
| Quality practitioners (cost, CARs, moisture) | Quality modules and `QUALITY_*` roles | CONFIRMED |
| Safety / EHS practitioners | Safety modules and `SAFETY_*` / `PSM_ADMIN` roles | CONFIRMED |
| Machine/system connector identity | Access finishing sync with connector credentials | CONFIRMED |
| External public users | No public self-registration or anonymous business UI | CONFIRMED (absence) |

### Major business functions

- Quality moisture analysis (finishing measurements)  
- Quality cost of quality / cost of poor quality tracking  
- Corrective Action Reports (CARs) and related actions  
- Safety incident and near-miss records and monthly metrics  
- Safety observations  
- Safety performance (worked hours) and TRIR experience  
- Process Safety Management (PHA studies, recommendations, actions, notifications)  
- Cross-module “My Assignments”  
- PDF/Excel operational report exports  
- User, role, permission, and audit administration  
- Optional email notifications and delivery administration  

### Important workflows (high level)

1. Administrator creates a user and issues a one-time password setup link; the user sets a password and signs in.  
2. Authorized users enter or import operational records (quality/safety/PSM) through the web UI or CLI import tooling.  
3. The Windows connector periodically reconciles Access finishing averages into PostgreSQL via the ingestion API.  
4. Users view dashboards, filter by reporting periods, manage assignments, and export PDF/Excel reports.  
5. Domain events may enqueue email; workers/providers deliver when email is enabled.  

### General information handled

Operational and EHS-related business data: quality measurements and cost/CAR records; safety incidents, near misses, observations, hours, TRIR history; PSM studies and actions; user identity and role assignments; audit events; notification outbox/delivery metadata. No evidence of payment card processing or public customer self-service.

### Systems supported or interacted with

- Host-managed PostgreSQL (system of record for platform data)  
- Microsoft Access finishing query (`qryFINISHING-AVG`) via ODBC connector  
- Optional SMTP and/or Resend for outbound email  
- Expected Nginx reverse proxy on the Ubuntu host (EXTERNAL / NOT VERIFIABLE for concrete config)  

---

## Architecture at a Glance

```
USER / CALLING SYSTEM
        ↓
PRESENTATION / INTERFACE   (Next.js web UI in the browser)
        ↓
APPLICATION / BUSINESS LOGIC   (FastAPI modular monolith)
        ↓
DATA / INTEGRATION LAYER   (SQLAlchemy ORM; ingestion API; email providers; reports)
        ↓
DATABASE / FILES / EXTERNAL SYSTEMS   (PostgreSQL; Access via connector; SMTP/Resend)
```

### Presentation / Interface

- **Purpose:** Deliver the signed-in operations UI (navigation, dashboards, forms, exports).  
- **Technology:** Next.js 16 App Router, React 19, TypeScript, Tailwind CSS, TanStack Query/Table, ECharts.  
- **Major components:** App shell/sidebar; Quality and Safety feature modules; Administration and System pages; login and password-setup pages.  
- **Enters:** Browser navigation and user actions.  
- **Leaves:** Same-origin HTTPS (or local HTTP in development) requests to `/api/v1/...`.  

### Application / Business Logic

- **Purpose:** Authenticate users and connectors; enforce permissions; implement Quality, Safety, reports, assignments, notifications, and administration rules.  
- **Technology:** FastAPI, Pydantic, SQLAlchemy 2, Alembic, Python 3.13.  
- **Major components:** Auth/admin services; domain packages under `apps/api/app/` (quality, safety, reports, notifications, assignments, ingestion, audit).  
- **Enters:** HTTP REST requests from the web proxy or machine clients.  
- **Leaves:** Database transactions; report file bytes; email outbox rows / SMTP or Resend calls; JSON responses.  

### Data / Integration Layer

- **Purpose:** Persist and retrieve application data; ingest machine batches; render exports; send email.  
- **Technology:** SQLAlchemy/psycopg; openpyxl/reportlab; SMTP; Resend HTTP; connector ODBC/HTTPS.  
- **Major components:** ORM models and repositories; ingestion endpoint; notification outbox/worker; Access finishing sync agent.  
- **Enters:** Validated API payloads and connector batches.  
- **Leaves:** Rows in PostgreSQL schemas; outbound email; files returned to the browser.  

### Database / External Systems

- **Purpose:** Durable storage and external source/delivery systems.  
- **Technology:** PostgreSQL (schemas `core`, `quality`, `safety`, `notifications`); Microsoft Access; email providers; reverse proxy.  
- **Major components:** Host PostgreSQL; Access `.accdb` source; SMTP/Resend; Nginx (expected).  

---

## Logical Architecture Diagram

```mermaid
flowchart TB
  subgraph Users["Users"]
    Browser["Web browser"]
  end

  subgraph WindowsHost["Windows host EXTERNAL"]
    Sched["Task Scheduler"]
    Connector["access-finishing-sync"]
    AccessDB[("Microsoft Access .accdb")]
    Sched --> Connector
    Connector -->|"ODBC read-only"| AccessDB
  end

  subgraph UbuntuHost["Ubuntu application host"]
    Nginx["Nginx reverse proxy\nEXTERNAL / NOT VERIFIABLE"]
    subgraph Compose["Docker Compose network: app"]
      Web["Next.js web\n:3000 localhost"]
      API["FastAPI API\n:8000 localhost"]
      Web -->|"HTTP rewrite /api/*"| API
    end
    PG[("Host-managed PostgreSQL")]
    Workers["Notification / PSM mail workers\nCLI processes"]
    Nginx --> Web
    Nginx --> API
    API -->|"SQL / psycopg"| PG
    Workers --> API
    Workers --> PG
  end

  subgraph Email["Optional email"]
    SMTP["SMTP relay"]
    Resend["Resend API"]
  end

  Browser -->|"HTTPS CONFIRMED expectation"| Nginx
  Connector -->|"HTTPS REST\nBearer + X-Connector-Id"| Nginx
  API -.->|"SMTP when enabled"| SMTP
  Workers -.->|"HTTPS when enabled"| Resend
```

Notes for readers:

- Compose publishes web and API only on `127.0.0.1` (CONFIRMED).  
- Nginx is documented as the production front door but its configuration is not in this repository (EXTERNAL).  
- PostgreSQL is intentionally **not** a Compose service (CONFIRMED).  

---

## User Interaction

### How users access the application

Users open the application in a web browser at the organization’s configured application URL. Locally, Compose serves the UI at `http://localhost:3000`. Production access is expected via hostname over HTTPS through Nginx (**CONFIRMED** as design intent in README; **EXTERNAL** for actual URL and network placement).

### Device and browser requirements

- **CONFIRMED:** Modern browser features are assumed (`fetch`, `localStorage`/`sessionStorage`, native `<dialog>`, ES2017 target).  
- **UNKNOWN:** Formal supported-browser matrix is not published in the repository.  
- **INFERRED:** Desktop and tablet browsers are intended; the UI adapts the sidebar to a drawer on narrower viewports. No native mobile app is present.

### Installed-client requirements

Ordinary users do not install a desktop client. The Access finishing sync agent is a separate Windows Python installation for operations/integration staff or a service account, not for end-user interactive use.

### Authentication experience

1. User navigates to the site and is redirected to `/login` if no session cookie is present (web edge convenience check).  
2. User signs in with email and password.  
3. API sets an HttpOnly session cookie.  
4. New users set passwords via one-time links on `/setup-password` (token carried in the URL fragment).  
5. Session ends on sign-out, idle timeout, absolute lifetime, or account deactivation.

### Major user roles identifiable from the repository

Standard seeded roles (**CONFIRMED**): `ADMIN`, `QUALITY_ADMIN`, `QUALITY_USER`, `SAFETY_ADMIN`, `SAFETY_USER`, `PSM_ADMIN`, `CONTRIBUTOR`, `VIEWER`. Administrators may adjust role permissions after seeding; the database is authoritative.

### Interaction with other systems

End users do not interact directly with PostgreSQL or Access. They may receive email generated by the platform when email delivery is enabled. Integration operators maintain the Windows connector and Access/ODBC environment separately.

### Offline operation

**Not Applicable / No.** The application is online-dependent. There is no offline-first client database or sync queue for business records in the web client.

---

## Major Application Components

### Web Frontend (`apps/web`)

- **Purpose:** Browser UI for all interactive modules.  
- **Technology:** Next.js 16, React 19, TypeScript, Tailwind, TanStack Query.  
- **Runs On:** Docker `web` service (Node standalone) or local Node 24.  
- **Communicates With:** FastAPI via same-origin `/api` rewrite.  
- **Data Handled:** Presentation of operational data; UI prefs in browser storage; session cookie only (HttpOnly).  
- **Architecture Status:** CONFIRMED  

### API Backend (`apps/api`)

- **Purpose:** Business logic, authorization, persistence, ingestion, reports, admin APIs.  
- **Technology:** FastAPI / Uvicorn, SQLAlchemy 2, Alembic, Python 3.13.  
- **Runs On:** Docker `api` service or local Uvicorn.  
- **Communicates With:** PostgreSQL; web tier; connectors; optional SMTP/Resend; CLI workers.  
- **Data Handled:** All durable platform business and identity data.  
- **Architecture Status:** CONFIRMED  

### PostgreSQL Database (host-managed)

- **Purpose:** System of record.  
- **Technology:** PostgreSQL accessed via SQLAlchemy URL (`postgresql+psycopg://...`).  
- **Runs On:** Host OS outside Compose (typical Ubuntu server).  
- **Communicates With:** API and migration/CLI processes.  
- **Data Handled:** Users/sessions/roles; quality; safety; notifications; audit; ingestion batch metadata.  
- **Architecture Status:** CONFIRMED (presence and schemas); EXTERNAL (exact production instance)  

### Access Finishing Sync Connector (`connectors/access-finishing-sync`)

- **Purpose:** Reconcile Access finishing averages into the platform.  
- **Technology:** Python, pyodbc, HTTPS client; Windows Credential Manager for secrets.  
- **Runs On:** Windows host with Access ODBC driver; scheduled by Task Scheduler.  
- **Communicates With:** Access (ODBC read-only); Operations Platform ingestion API (HTTPS).  
- **Data Handled:** Moisture/color/bulk-density averages by date/campaign/lot/location/product.  
- **Architecture Status:** CONFIRMED  

### Notification Outbox Worker

- **Purpose:** Deliver queued shared-platform email.  
- **Technology:** `python -m app.notifications.worker`; Resend provider.  
- **Runs On:** Same environment as API (typically scheduled on the application host).  
- **Communicates With:** PostgreSQL outbox tables; Resend API.  
- **Data Handled:** Notification events, templates, delivery attempts.  
- **Architecture Status:** CONFIRMED (code); EXTERNAL (exact production schedule)  

### PSM SMTP Notification Commands

- **Purpose:** Queue/deliver Process Safety Management reminder/action emails via SMTP.  
- **Technology:** `python -m app.safety.psm.notifications`; stdlib SMTP.  
- **Runs On:** Application host / API container context.  
- **Communicates With:** PostgreSQL; SMTP relay.  
- **Data Handled:** PSM notification outbox rows.  
- **Architecture Status:** CONFIRMED  

### Reverse Proxy (Nginx)

- **Purpose:** Terminate TLS and expose localhost-bound containers.  
- **Technology:** Nginx (documented expectation).  
- **Runs On:** Ubuntu host.  
- **Communicates With:** Browsers, connector, web, API.  
- **Data Handled:** HTTP(S) traffic only.  
- **Architecture Status:** EXTERNAL / NOT VERIFIABLE (not configured in this repository)  

---

## Application Layers

### Presentation Layer

**Applicable.** Browser UI implemented as a Next.js App Router application. Thin route pages under `apps/web/src/app` compose feature modules under `apps/web/src/features`. Navigation is centrally defined. Several top-level modules render a “not configured” placeholder until a data source is connected.

### Business Logic Layer

**Applicable.** Server-side in the FastAPI modular monolith. Domain packages implement Quality, Safety, PSM, reports, assignments, auth, and notifications. The web UI also applies permission gating for convenience, but the API is the authoritative enforcement point (CONFIRMED by code comments and authorization design).

### Data Access Layer

**Applicable.** SQLAlchemy 2 ORM models and repositories against PostgreSQL schemas `core`, `quality`, `safety`, and `notifications`. Alembic manages schema evolution. Moisture analysis can optionally read development fixture data instead of the database when explicitly configured (refused in production).

### Integration Layer

**Applicable.** Machine ingestion REST endpoint; Windows Access connector; optional SMTP and Resend email; Excel/legacy import CLI utilities; unified report export endpoint. No ERP/MES integration code was identified in this repository.

---

## Data Architecture

| Data store | Technology | Local/Remote | Purpose | Types of information | Access method | Persistence | Config source | Backup | Status |
|------------|------------|--------------|---------|----------------------|---------------|-------------|---------------|--------|--------|
| Platform database | PostgreSQL | Remote to containers (host-managed) | System of record | Users, sessions, roles, audit, quality, safety, notifications, ingestion metadata | SQLAlchemy / psycopg | Durable | `DATABASE_URL` env | Documented as DBA responsibility before migrate | CONFIRMED / EXTERNAL for ops |
| Moisture fixtures | In-repo fixture files | Local to API process | Dev/demo moisture reads | Labeled development measurement data | File/fixture loader when `MOISTURE_DATA_SOURCE=fixture` | Source-controlled samples | Env flag | N/A | CONFIRMED |
| Microsoft Access source | Access `.accdb` + saved query | Remote/local to Windows connector | Upstream finishing averages | Moisture/color/BD averages | ODBC read-only | Durable outside platform | Connector TOML / paths | EXTERNAL | CONFIRMED connector; EXTERNAL file location |
| Browser storage | localStorage / sessionStorage | Local to browser | UI preferences / accordion state | Display settings; UI open-state | Browser APIs | Persistent prefs; session UI state | N/A | User device | CONFIRMED |
| Connector logs/locks | Files on Windows | Local to connector host | Operational logging and run exclusivity | Run logs; lock files | Filesystem | Persistent logs (retention EXTERNAL) | Connector config | EXTERNAL | CONFIRMED |
| Email providers | SMTP / Resend | External services | Outbound notifications | Message content derived from events | SMTP / HTTPS API | Provider-side (EXTERNAL) | Env vars | EXTERNAL | CONFIRMED optional |

PostgreSQL schemas owned by the application (**CONFIRMED**): `core`, `quality`, `safety`, `notifications`. Credentials are supplied by environment variables and are not reproduced in this report.

---

## Primary Data Flow

### Interactive user flow

1. User opens the web application in a browser.  
2. If no session cookie is present, the user is directed to sign in.  
3. The web UI sends API requests to same-origin `/api/v1/...`; Next.js rewrites them to the API service.  
4. The API authenticates the session cookie, loads effective permissions, and authorizes the action.  
5. Business logic validates input and reads/writes PostgreSQL.  
6. Significant administrative and domain actions may write audit events.  
7. The API returns JSON (or a PDF/Excel blob for exports).  
8. The UI renders dashboards, forms, or downloads.  

### Machine ingestion flow (Access finishing)

1. Windows Task Scheduler starts `access-finishing-sync --run-once`.  
2. The connector acquires a lock, reads its secret, and queries Access for a reconciliation date window.  
3. Rows are validated locally; empty/invalid/oversized windows are not submitted.  
4. One authoritative batch is POSTed to `/api/v1/ingestion/quality/finishing/batches` with connector identity headers.  
5. The API authenticates the connector, applies the reconciliation window, and persists current finishing measurements.  
6. The connector logs the server result and exits.  

### Email notification flow (when enabled)

1. A domain event creates notification/outbox rows in PostgreSQL.  
2. A worker or background task claims pending rows.  
3. Delivery is attempted through Resend (shared platform) or SMTP (PSM legacy path).  
4. Delivery status is recorded for administration screens.  

### Alternate flows

- **Legacy/Excel imports:** Operator runs domain-specific CLI import modules with mapping templates under `apps/api/import_templates/`.  
- **Report export:** UI requests `POST /api/v1/reports/{key}/export`; API renders PDF or Excel.  
- **Fixture moisture (non-production):** API serves labeled fixture data when configured; production requires database mode.  

---

## Authentication and Identity

This section describes identity architecture only; it is not a security assessment.

### Whether authentication exists

**Yes (CONFIRMED).** Interactive users and machine connectors both authenticate.

### How users authenticate

- Local platform accounts: email + password.  
- Passwords hashed with Argon2id; minimum length 12.  
- One-time password setup/reset links (digest stored; raw token not persisted).  
- Account lockout after repeated failures (configurable).  

### Local vs external identity

**Local / application-managed (CONFIRMED).** Users, roles, and permissions live in PostgreSQL and are administered in the application. No Active Directory, Entra ID, or OIDC/OAuth integration was found in the repository.

### Session / token mechanism

- Opaque session token in HttpOnly cookie (`__Host-op_session` or `op_session`).  
- Only a SHA-256 digest is stored server-side.  
- Idle and absolute session lifetimes are configurable.  
- Mutating requests require application request header `X-Requested-With: operations-platform`.  

### User-role model

Permission-based RBAC: User → roles → permissions. Effective permissions are the union of active roles. Standard roles are seeded; administrators can adjust permissions afterward under API rules.

### Service identities

Machine connectors authenticate with `X-Connector-Id` and `Authorization: Bearer <secret>`. The API stores SHA-256 digests of connector secrets in configuration (`INGESTION_CONNECTORS`), not the secrets themselves. Ingestion can be disabled entirely (default).

### Offline identity

**Not Applicable.** No offline credential store for business use.

### External authentication dependencies

None required for sign-in. Optional email delivery may be used to communicate password links operationally, but link issuance also works via operator CLI printing a link (**CONFIRMED**).

---

## External Systems and Integrations

| System | Purpose | Direction | Technology/protocol | Information exchanged | Required for normal operation | Availability impact if unavailable | Status |
|--------|---------|-----------|---------------------|----------------------|-------------------------------|------------------------------------|--------|
| PostgreSQL | System of record | App → DB | SQL (psycopg) | All durable platform data | Yes | Most features fail readiness / return errors | CONFIRMED |
| Nginx (or equivalent reverse proxy) | TLS and public entry | Clients ↔ App | HTTPS/HTTP | Web and API traffic | Yes in documented production model | Users/connectors cannot reach localhost-bound services from outside the host | EXTERNAL |
| Microsoft Access | Source finishing measurements | Connector → Access | ODBC | Finishing averages query results | Partial (only moisture ingestion from Access) | Moisture DB refresh from Access stops; other modules continue | CONFIRMED connector |
| SMTP relay | PSM email delivery | App → SMTP | SMTP (STARTTLS/TLS/none) | Notification messages | No (optional) | PSM emails queue/not sent | CONFIRMED optional |
| Resend | Shared email delivery | Worker → Resend | HTTPS API | Notification messages | No (optional) | Shared notifications not delivered; may affect readiness if production live mode misconfigured | CONFIRMED optional |
| Windows Task Scheduler | Trigger connector | Host → Connector | OS scheduler | Process start | Partial for ingestion freshness | Ingestion becomes stale until run manually | EXTERNAL schedule; CONFIRMED design |
| DNS / corporate network | Name resolution and reachability | Clients ↔ Host | IP/DNS | Connectivity | Yes for named HTTPS access | Access depends on environment | EXTERNAL |

Ordinary language/runtime packages (npm, uv/PyPI) are build/runtime libraries, not business external systems, and are omitted here.

---

## Network and Communication Architecture

| Source | Destination | Purpose | Protocol | Port | Encrypted | Required | Status |
|--------|-------------|---------|----------|------|-----------|----------|--------|
| Browser | Reverse proxy / web origin | Load UI and call `/api/*` | HTTPS (prod expectation); HTTP localhost in dev | Not fixed in repo | Yes (prod expectation) / No (local default) | Yes | CONFIRMED pattern; EXTERNAL exact prod |
| Next.js web container | API container | Server-side `/api` rewrite | HTTP on Docker `app` network | 8000 (container) | No (private bridge) | Yes | CONFIRMED |
| API container | Host PostgreSQL | Persist/query data | PostgreSQL/TCP via `host.docker.internal` | Example 5432 in docs only | Unknown | Yes | CONFIRMED path; port EXTERNAL unless set in env |
| Windows connector | API HTTPS origin | Submit finishing batches | HTTPS REST | Unknown (not hard-coded) | Yes (design; truststore) | Conditional (ingestion) | CONFIRMED |
| Connector | Access DB file | Read query | ODBC / filesystem or UNC | N/A | Unknown | Conditional | CONFIRMED |
| API / workers | SMTP host | Send PSM mail | SMTP | Configurable (example 587) | Conditional (`starttls`/`tls`/`none`) | No | CONFIRMED |
| Workers | Resend API | Send shared mail | HTTPS | Unknown (provider) | Yes | No | CONFIRMED |
| Operator workstation | Ubuntu host | Deploy via git/ssh (typical) | Git/SSH (EXTERNAL) | Unknown | Unknown | For releases | EXTERNAL |

Compose publishes `127.0.0.1:${WEB_PORT:-3000}` and `127.0.0.1:${API_PORT:-8000}` only (**CONFIRMED**). Wider firewall, TLS termination, and load-balancing details are outside the repository.

---

## Local Storage and Client-Side Data

| Item | Location | Nature | Status |
|------|----------|--------|--------|
| Session cookie | Browser cookie jar (HttpOnly) | Persistent for session lifetime | CONFIRMED |
| Display preferences | `localStorage` keys `display:<surface>` | Persistent UI prefs | CONFIRMED |
| Incident data-entry accordion state | `sessionStorage` | Temporary (tab session) | CONFIRMED |
| React Query cache | Browser memory | Temporary | CONFIRMED |
| Password setup token | URL fragment only | Transient; removed from address bar | CONFIRMED |
| Connector logs | Windows `logs/` under install directory (documented pattern) | Persistent operational logs | CONFIRMED design |
| Connector locks | Windows `locks/` | Temporary exclusivity | CONFIRMED |
| Container tmpfs `/tmp` | Containers | Temporary | CONFIRMED |
| Web `.next/cache` tmpfs | Web container | Temporary | CONFIRMED |

No SQLite or offline business database was identified for the web or API applications.

---

## Offline and Synchronization Model

**Not Applicable** for the web application and API as an offline-capable system.

Related synchronization behavior that **does** exist:

- The Access connector performs **online scheduled reconciliation** of a date window into PostgreSQL. It is not an offline client queue.  
- If the API is unreachable, the connector fails that run; it does not accumulate a durable multi-run offline outbox in the reviewed design beyond retrying the same in-flight batch submission.  
- After successful submission, the API’s reconciliation window is authoritative for that source/window (**CONFIRMED** by connector/API contract).  

---

## Major Technology Dependencies

### Runtime

- Python 3.13 (API)  
- Node.js 24 (web build/runtime image)  
- Python ≥3.12 (connector)  
- Docker Engine / Compose v2.24+ (documented)  

### Framework

- FastAPI, Uvicorn, Pydantic, Pydantic Settings  
- Next.js 16.3.8, React 19.2.8  

### Database

- PostgreSQL (host-managed)  
- SQLAlchemy 2, Alembic, psycopg 3  

### Frontend

- TypeScript, Tailwind CSS 4, TanStack Query/Table, ECharts, shadcn/ui-style components  

### Backend

- argon2-cffi, nh3, openpyxl, reportlab, tzdata  

### Desktop Platform

- Windows + Access Database Engine / ODBC for connector only  

### Authentication

- Application-local accounts and sessions (no external IdP package dependency)  

### Integration

- pyodbc, HTTPS client + truststore (connector)  
- SMTP; Resend HTTP API  

### Build / Packaging

- uv + `uv.lock` (API, connector)  
- npm + `package-lock.json` (web)  
- Multi-stage Dockerfiles; Compose project `operations-platform`  

### External Services

- PostgreSQL host  
- Optional SMTP  
- Optional Resend  
- Expected Nginx  

Application version markers: API/web package versions **0.1.0** (**CONFIRMED**).

---

## Deployment Architecture

### What gets deployed

1. **API container image** built from `apps/api` (application code + Alembic).  
2. **Web container image** built from `apps/web` (Next.js standalone server).  
3. **Host `.env`** supplying runtime configuration (never committed).  
4. **Optional:** Windows connector install directory, config, and scheduled task on a separate host.  
5. **Host PostgreSQL** database/schemas/roles managed outside Compose.  

### Where it runs

- Documented production pattern: Ubuntu host with Docker Compose; containers bound to localhost; Nginx in front (**CONFIRMED** docs; Nginx config EXTERNAL).  
- Connector: Windows host with Access connectivity (**CONFIRMED**).  

### Configuration required

Environment variables for database URL, environment name, session/cookie settings, ingestion mode/connectors, moisture data source, SMTP/Resend/email flags, public app URL, ports. See Environment and Configuration.

### Supporting services required

PostgreSQL; reverse proxy/TLS for production access; optional email providers; Windows Task Scheduler for ingestion freshness.

### Persistent storage required

PostgreSQL data directory (EXTERNAL management); server `.env`; optional connector logs; database backups before migrations (documented operational expectation).

### External infrastructure required

Git remote for pull-based deploy; DNS/certificates for HTTPS hostname; network path from Windows connector to API origin.

### Completeness note

Exact production hostnames, certificate management, backup tooling, and monitoring stack are **not** fully specified in-repo (**EXTERNAL / UNKNOWN** as applicable).

---

## Environment and Configuration

Configuration is primarily **environment-variable driven** (Compose + pydantic-settings). `.env` is git-ignored. Major categories:

| Category | Examples (names only) | Status |
|----------|----------------------|--------|
| Ports / process | `WEB_PORT`, `API_PORT`, `ENVIRONMENT`, `LOG_LEVEL` | CONFIRMED |
| Database | `DATABASE_URL` | CONFIRMED |
| Moisture source | `MOISTURE_DATA_SOURCE` | CONFIRMED |
| Ingestion / connectors | `INGESTION_AUTH_MODE`, `INGESTION_CONNECTORS` | CONFIRMED |
| Sessions / login | `SESSION_*`, `PASSWORD_LINK_HOURS`, `LOGIN_*` | CONFIRMED |
| SMTP / public URL | `SMTP_*`, `APP_PUBLIC_URL` | CONFIRMED |
| Shared email / Resend | `EMAIL_*`, `RESEND_API_KEY` | CONFIRMED |
| Web build-time API target | `API_INTERNAL_URL` | CONFIRMED |
| Connector (Windows) | TOML + Credential Manager / env in development | CONFIRMED |

Secrets are referenced by purpose only and are not reproduced here.

---

## Background and Automated Processing

| Process | Trigger | Purpose | Input | Output | Dependencies |
|---------|---------|---------|-------|--------|--------------|
| Access finishing sync | Windows Task Scheduler (`--run-once`, documented hourly) | Reconcile Access finishing averages | Access query window | Ingestion API batch | Access, network, API connector auth, PostgreSQL |
| Shared notification worker | Manual/scheduled CLI `app.notifications.worker process` | Deliver outbox email via Resend | Outbox rows | Provider send + status | PostgreSQL, Resend when enabled |
| PSM notifications `remind` / `deliver` | CLI / API background tasks when mail enabled | PSM email lifecycle | PSM outbox / due actions | SMTP send + status | PostgreSQL, SMTP when enabled |
| Alembic migrations | Operator during deploy | Schema upgrade | Migration scripts | Updated DB schema | PostgreSQL |
| Legacy import CLIs | Operator-initiated | Load historical Excel/workbook data | Files + mapping templates | DB rows + import run metadata | PostgreSQL |

If email is disabled, outbox/event rows may still be written but providers are not called (**CONFIRMED** by configuration model).

---

## Logging and Operational Visibility

### Application logging

- API uses Python `logging` with configurable `LOG_LEVEL` (console/container logs).  
- Connector writes operational logs under its Windows install `logs/` directory (documented).  
- Compose health checks probe API `/api/v1/health` and web `/`.  
- API readiness endpoint `/api/v1/health/ready` checks database/migration state and, in some production email modes, email configuration readiness.  

### Audit logging

- Application audit events are persisted in the database (`core.audit_events`) and viewable to authorized administrators under System/Administration audit UI.  
- This is **application audit history**, distinct from infrastructure SIEM/monitoring (EXTERNAL if present).  

### External monitoring

Not defined in this repository (**EXTERNAL / UNKNOWN**).

---

## Build and Release Model

```
Developer Source
        ↓
Build (Docker multi-stage / uv / npm)
        ↓
Testing (pytest, ruff, vitest, eslint, typecheck — local)
        ↓
Package/Artifact (container images; optional connector venv)
        ↓
Deployment (git pull on Ubuntu → compose build/up → alembic upgrade)
```

| Topic | Finding | Status |
|-------|---------|--------|
| Build tooling | Dockerfiles; uv; npm | CONFIRMED |
| Package managers | uv.lock; package-lock.json | CONFIRMED |
| Main build commands | `docker compose build`; `uv sync`; `npm ci` / `npm run build` | CONFIRMED |
| Test frameworks | pytest (API/connector), vitest/eslint (web) | CONFIRMED |
| CI/CD system | None in repository | CONFIRMED (absence) |
| Generated artifacts | `operations-platform/api:local`, `operations-platform/web:local` images; Next standalone | CONFIRMED |
| Release mechanism | Manual git-based server deploy documented in `docs/deploy-ubuntu.md` | CONFIRMED |
| Environment promotion | Not formally pipeline-defined | UNKNOWN / EXTERNAL |

---

## Major Trust Boundaries

| Boundary | Why it exists | What crosses it |
|----------|---------------|-----------------|
| User → Web application | Separate human clients from application servers | HTTPS pages, forms, downloads; session cookie |
| Browser → API (via web rewrite / proxy) | Keep database and secrets off the client; centralize authorization | JSON API calls; report bytes; auth cookies/headers |
| Connector → API | Machine identity distinct from human sessions | Authenticated ingestion batches |
| Connector → Access database | Read-only extraction from legacy source system | ODBC query results |
| API → PostgreSQL | Persist authoritative business and identity data | SQL over configured connection |
| API/workers → Email providers | Optional outbound messaging | Email content and delivery metadata |
| Localhost containers → Reverse proxy | Expose hardened localhost services safely | Proxied HTTP(S) |

No threat modeling is performed in this document.

---

## Operational Dependencies

| Dependency | Classification | If unavailable |
|------------|----------------|----------------|
| API container / process | CRITICAL | UI cannot perform business operations |
| Web container / process | CRITICAL | Users cannot load the application UI |
| PostgreSQL | CRITICAL | Readiness fails; persistence unavailable |
| Reverse proxy / TLS hostname path | CRITICAL (documented production access model) | External users/connectors cannot reach localhost binds |
| Session/identity data in DB | CRITICAL | Sign-in and authorization fail |
| Access DB + connector schedule | IMPORTANT | Access-sourced moisture refresh stops; other modules continue |
| SMTP | OPTIONAL | PSM email not delivered |
| Resend / shared email | OPTIONAL | Shared notifications not delivered; misconfigured live production mode can fail readiness |
| Internet egress | OPTIONAL / CONDITIONAL | Needed for Resend; not inherently required for intranet-only use |
| Internal network / DNS | CRITICAL for named access | Clients cannot resolve/reach the app |

---

## Key Architectural Characteristics

| Characteristic | Answer | Notes |
|----------------|--------|-------|
| Web Based | Yes | |
| Desktop Installed | Partial | Only the Windows connector is installed software; end users use browsers |
| Mobile/Tablet Capable | Partial | Responsive web UI; no native app; formal mobile support undocumented |
| Offline Capable | No | |
| Central Database | Yes | Host-managed PostgreSQL |
| Local Database | No | No app SQLite/Access as platform store |
| API Present | Yes | FastAPI `/api/v1` |
| External API Dependency | Partial | Resend optional; no mandatory third-party business API |
| File Share Dependency | Partial | Access file may be on UNC path for connector (EXTERNAL path) |
| Active Directory Dependency | No | |
| Microsoft Entra ID Dependency | No | |
| Email Integration | Partial | Optional SMTP and Resend |
| Background Processing | Yes | Workers / background tasks |
| Scheduled Processing | Yes | Connector Task Scheduler; expected worker schedules |
| Cloud Dependency | Partial | Only if Resend (SaaS) is enabled |
| Internet Dependency | Partial | Not required for core intranet use; required for SaaS email |
| Internal Network Dependency | Yes | |
| Import Capability | Yes | Excel/legacy CLI imports; PSM upload paths |
| Export Capability | Yes | PDF/Excel reports |
| Role-Based Access | Yes | |
| Audit Logging | Yes | Database-backed application audit events |
| Containerized | Yes | Web + API |
| CI/CD Present | No | No in-repo pipeline |
| Legacy Technology Present | Partial | Integrates with Microsoft Access; contains legacy import paths from spreadsheets |

---

## Items Requiring External Confirmation

| Item | What the repository shows | What remains unknown | Likely confirmer |
|------|---------------------------|----------------------|------------------|
| Production server identity/location | Ubuntu Compose deploy procedure | Hostname, site, owner | IT / Infrastructure / Application Owner |
| Production PostgreSQL instance | Host-managed; example DB/role names | Actual server, HA, versions, permissions | Database Administrator |
| Nginx/TLS configuration | Documented expectation; localhost binds | Concrete vhosts, certs, upstreams | Infrastructure / Cybersecurity |
| Firewall / network segmentation | Localhost publish only in Compose | Allowed client networks, connector path | Infrastructure / Cybersecurity |
| Load balancer / multiple hosts | Single-host Compose docs | Whether scaled beyond one host | Infrastructure |
| Backup and restore tooling | Backup-before-migrate guidance | Schedules, retention, tested restores | Database Administrator / IT |
| Disaster recovery | Rollback notes for code/DB | Formal DR site/RPO/RTO | IT / Application Owner |
| Identity operations at scale | Local accounts only in code | Whether future IdP is planned | Application Owner / Identity Administrator |
| Production env values | `.env.example` catalog | Live values (not to be copied into docs) | Application Owner / IT |
| Email provider tenancy | SMTP and Resend options | Which is used in production, if any | Application Owner / Microsoft 365 or email admin |
| Connector host and Access path | Documented patterns | Actual Windows host, UNC, service account | Application Owner / IT |
| Monitoring/alerting | Health endpoints only | SIEM, uptime checks, log aggregation | IT / Cybersecurity |
| Change approval / release cadence | Manual deploy doc | CAB process, frequency | Application Owner |
| DNS and certificate lifecycle | HTTPS expectation | Registrars, ACME/internal CA | Infrastructure |
| Code signing | Not present for web/API containers | Whether organizational image signing exists | Cybersecurity / IT |

These items are unknowns of production infrastructure visibility, not findings of defect.

---

## Architecture Conclusion

This repository implements a **modular operations web platform**: a browser UI and a FastAPI backend that together manage Quality and Safety operational work, with additional modules reserved for later delivery.

It executes primarily as **two hardened Docker containers on an Ubuntu host**, with **PostgreSQL managed on the host** rather than inside Compose. A **Windows connector** optionally feeds finishing quality measurements from Microsoft Access. Production exposure is designed to occur through a **reverse proxy terminating HTTPS**, while containers themselves listen only on localhost.

Durable data lives in **PostgreSQL** across `core`, `quality`, `safety`, and `notifications` schemas. Access remains an upstream source system for one ingestion path. Browser storage holds only UI preferences/state, not the business system of record.

Users interact through a **signed-in web application** using local email/password accounts, database sessions, and role-based permissions. They do not connect to the database directly. Machine ingestion uses a separate connector credential model.

Information typically moves from user or connector → web/API trust boundary → authorized business logic → PostgreSQL, with optional branches to report files and email providers. Background workers and scheduled connector runs keep notifications and Access reconciliation moving without end-user action.

The most important architectural dependencies are the **API**, **web UI**, **PostgreSQL**, and the **network path through the reverse proxy**. Email and Access ingestion are important for specific workflows but are not required for every module to function.

Substantial production infrastructure—exact hosts, TLS/Nginx config, backups, monitoring, and live environment settings—**cannot be verified from this repository alone** and must be confirmed with IT, database, and application owners. Based on strong in-repo evidence for the application stack and intentional externalization of infrastructure concerns, overall architecture confidence is **MEDIUM**.
