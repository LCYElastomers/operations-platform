# Repository Inventory

| Field | Value |
| --- | --- |
| Repository | operations-platform |
| Application name | Operations Platform |
| Assessment date | 2026-11-11 |
| Branch | `main` |
| Commit | `bc69037b8029508b84eb7741ebaa8449f620a23f` |
| Evidence | `evidence/assessment-metadata.txt` |

## System description

The Operations Platform is a modular internal web application for plant operations management. Implemented modules include Quality (moisture / finishing measurements, Cost of Poor Quality, Corrective Action Reports), Safety (incidents, near misses, observations, performance / TRIR, Process Safety Management), assignments, reporting/export, administration of users and roles, and an email notification platform.

Primary users are plant and EHS staff, quality staff, PSM practitioners, supervisors, and administrators. Authentication is local email/password with server-side sessions. A separate Windows connector agent reads Microsoft Access finishing data and posts batches to a machine-authenticated ingestion API.

Documentation note: the top of `README.md` still states the repository is a “skeleton only.” The codebase and migrations show a substantially implemented platform. Inventory below is based on implementation, not that outdated sentence.

## Architecture (observed)

- **Web**: Next.js 16 App Router (TypeScript, React 19, Tailwind) in `apps/web`, proxies `/api/*` to FastAPI.
- **API**: FastAPI + SQLAlchemy 2 + Alembic + Pydantic Settings in `apps/api`, Python 3.13, managed with `uv`.
- **Database**: Host-managed PostgreSQL (not in Compose). Schemas include `core`, `quality`, `safety`.
- **Connector**: `connectors/access-finishing-sync` (Python/`uv`), Windows Credential Manager for secrets, talks to API over HTTPS.
- **Deploy**: Docker Compose (`compose.yml`) on Ubuntu; hardened containers; Nginx referenced for production fronting (not in this repo). Deploy steps in `docs/deploy-ubuntu.md`.

## Significant components

| Component | Version / identity | Purpose | Security relevance | Evidence source |
| --- | --- | --- | --- | --- |
| Next.js web app | next `16.3.8` (lock/installed) | UI + reverse proxy rewrites | Auth UX, headers, dependency advisories | `apps/web/package.json`, `package-lock.json`, `node_modules/next` |
| FastAPI API | fastapi `>=0.142.2` (locked via uv.lock) | Business API | AuthN/Z, validation, audit | `apps/api/pyproject.toml`, `uv.lock` |
| PostgreSQL | Host-managed (external) | System of record | Data confidentiality/integrity | README, `docs/deploy-ubuntu.md` |
| Alembic | `1.20.0` (export) | Schema migrations | Schema integrity, seed permissions | `apps/api/alembic` |
| argon2-cffi | `>=25.1` | Password hashing | Credential protection | `credentials.py` |
| nh3 | `>=0.3.7` | HTML sanitization | XSS in email HTML | `notifications/templates.py` |
| openpyxl / reportlab | declared deps | Excel/PDF exports | Export injection / data leakage | `reports/` |
| Docker Compose stack | compose v2 assumed | Local/prod container run | Network exposure, hardening | `compose.yml` |
| Access finishing sync | connector package | Machine ingestion | Secret handling, M2M auth | `connectors/access-finishing-sync` |
| Resend / SMTP | optional env | Email delivery | Secret handling, phishing via email | `.env.example`, `notifications/` |

## Languages, frameworks, package managers

| Area | Details |
| --- | --- |
| Languages | TypeScript/TSX, Python 3.13, Markdown docs, shell/PowerShell deploy notes |
| Package managers | npm (`package-lock.json`), uv (`uv.lock`) for API and connector |
| Build | `next build` (standalone), Docker multi-stage builds, `uv sync --locked` |
| Test | pytest (API), vitest (web), ruff (API lint; includes bandit-like `S` rules) |

## Authentication and authorization (summary)

- Interactive: Argon2id passwords, HttpOnly session cookies, CSRF custom header, lockout, idle/absolute session limits.
- Machine: connector ID + bearer secret; API stores SHA-256 digests.
- Authorization: fine-grained permissions unioned from active roles; server-side FastAPI dependencies.

## External integrations

- Host PostgreSQL
- Optional SMTP and Resend email
- Microsoft Access (via Windows connector ODBC/ACE on source host)
- Browser clients (internal users)

## CI/CD and security tooling present in repository

| Item | Status |
| --- | --- |
| GitHub Actions / other pipelines in repo | **Not found** under `.github/workflows` |
| Dependency audit in CI | **Not present** in repository |
| Secret scanning in CI | **Not present** in repository |
| Local security-oriented tests | Extensive auth/authz/ingestion/notification tests; plus new `tests/test_security_assessment.py` |

## Configuration and secrets handling

- All runtime config via environment variables (`.env.example`).
- `.env` git-ignored (per README and review of example).
- Production secrets expected on host / Windows Credential Manager, not in source.

## Tests currently present (high level)

- API: authorization, auth database, machine auth, finishing ingestion, notifications guards, module domain tests, migrations.
- Web: component and feature unit tests (vitest), including auth client tests.
- Connector: config, credentials, service, lock tests.

## Items not present

- Mobile application packaging
- Desktop Electron/Tauri packaging (connector is a Windows agent/service-style app, not Electron)
- Kubernetes / Terraform IaC in this repository
- Formal SBOM artifact checked into the repo (lockfiles available)
