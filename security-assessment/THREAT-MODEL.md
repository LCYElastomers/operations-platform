# Threat Model

| Field | Value |
| --- | --- |
| Application | Operations Platform |
| Assessment date | 2026-11-11 |
| Branch / commit | `main` / `bc69037b8029508b84eb7741ebaa8449f620a23f` |
| Method | STRIDE-informed, architecture-based (source review) |

## Assets

| Asset | Why valuable |
| --- | --- |
| User credentials and session tokens | Account takeover |
| Role/permission assignments | Privilege boundary |
| Safety incident / PSM / observation records | Safety, regulatory, reputational |
| Quality CAR / cost / moisture data | Product quality and commercial sensitivity |
| Audit events | Investigation integrity |
| Connector secrets / ingestion pipeline | Integrity of measurement data |
| Email delivery credentials and templates | Phishing / secret exposure |
| PSM attachment blobs | Sensitive evidence documents |
| Exported Excel/PDF reports | Bulk sensitive data leaving the system |

## Entry points

- Browser UI (Next.js) on published web port
- Same-origin `/api/*` rewritten to FastAPI
- Direct API port (Compose binds `127.0.0.1` only)
- Machine ingestion `POST /api/v1/ingestion/quality/finishing/batches`
- Auth endpoints (`/api/v1/auth/*`)
- Admin APIs (`/api/v1/admin/*`)
- Notification/email admin APIs
- Report export endpoints
- PSM attachment upload/download and PHA import upload
- CLI/bootstrap (`python -m app.auth.cli bootstrap-admin`, legacy import CLIs)
- Windows connector host (Access DB + Credential Manager)
- Git repository / deploy host `.env`

## Trust boundaries

1. Browser ↔ Web container (user session cookie)
2. Web container ↔ API container (private Compose network; server-side rewrite)
3. API ↔ PostgreSQL (host network via `host.docker.internal`)
4. Connector host ↔ API (HTTPS assumed; bearer secret)
5. API ↔ SMTP/Resend (outbound)
6. Administrator workstation ↔ deploy host / Credential Manager
7. Offline Access database ↔ connector process

## User and service roles

| Role / actor | Privileges (summary) |
| --- | --- |
| Anonymous | Health endpoints; public auth pages; no data APIs |
| VIEWER / module users | Read/write per permission catalog |
| Module admins | Broader module permissions |
| ADMIN | All permissions including user/role management |
| Connector service | Ingest to allowed `source_systems` only |
| Host/DBA | Database and host OS (outside app) |
| Deploy operator | Compose, `.env`, migrations |

## Threat register (STRIDE-informed)

| Threat ID | Asset / function | Attack scenario | Existing control | Evidence | Likelihood | Business impact | Risk | Treatment | Verification |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 Spoofing | Sessions | Steal or forge session cookie | Opaque random token; only hash stored; `__Host-`/Secure/HttpOnly/SameSite; idle/absolute expiry | `sessions.py`, SEC-TEST-004 | Low–Med (needs XSS or network) | High | Medium | Maintain headers/CSP; keep Secure | Code + unit tests |
| T-02 Spoofing | Connector | Replay or guess connector secret | High-entropy secret; digest compare; constant-time padding; mode default disabled | `machine_auth.py` | Low | High (data integrity) | Medium | Rotate digests; require connector mode in prod | Code + tests |
| T-03 Tampering | API writes | CSRF from another site | Custom header required; no CORS grant | `authorization.py`, SEC-TEST-005 | Low | High | Low–Med | Keep; add CSP | Tests |
| T-04 Tampering | Ingestion | Stale/conflicting batches | Batch ID conflict and stale batch checks | `ingestion_router.py` | Low | Med | Low | Keep | Tests |
| T-05 Tampering | Exports | Formula injection in Excel text | Typed cells for numbers; **text passed through** | `reports/excel.py` | Med | Med | Medium | Neutralize formula prefixes | SEC-MED-004 |
| T-06 Repudiation | Sensitive changes | Deny performing an action | `core.audit_events` with actor and old/new | `audit/recorder.py` | Low | Med | Low–Med | Ensure all sensitive paths audit; SIEM | Partial |
| T-07 Disclosure | DB dump | Read password hashes / tokens | Argon2id; token hashes only | `credentials.py` | Med (insider/backup) | High | Medium | Backup encryption; least privilege DB role | Code; infra UTV |
| T-08 Disclosure | Logs | Log secrets | SecretStr; tests forbidding secrets in logs | notifications/auth tests | Low | High | Low | Keep | Tests |
| T-09 Disclosure | Next.js vuln | RCE via vulnerable Next features | Partial: unused `use cache` / server actions; SVG not enabled | npm audit + code search | Low–Med | Critical if RCE | High | Upgrade Next.js | SEC-HIGH-001 |
| T-10 DoS | Auth | Password spray | Lockout after failures; uniform errors | `service.py` | Med | Med | Medium | Add IP/global rate limits | SEC-MED-003 |
| T-11 EoP | Permissions | Call admin API without role | Server-side permission checks | `test_authorization.py` | Low | Critical | Medium | Keep tests; access reviews | Tests |
| T-12 EoP | UI only | Hide button, call API | API enforces permissions; proxy is not authz | `proxy.ts` comments | Med (attempt) | High if fail-open | Low (controls present) | Keep server checks | Tests |
| T-13 Spoofing | Deploy | Mis-set `ENVIRONMENT` / ingestion mode | Production validators refuse unsafe combos | `config.py` | Med (ops error) | High | Medium | Deploy checklist; readiness | Tests |
| T-14 Disclosure | Attachments | Malware in Office/ZIP downloaded by staff | Extension allowlist, size limit, authz; **no AV** | `psm/reference.py` | Med | Med | Medium | AV / type tightening | SEC-LOW-001 |
| T-15 Tampering | Supply chain | Compromised npm/PyPI package | Lockfiles; Docker `uv sync --locked` | lockfiles, Dockerfiles | Low–Med | High | Medium | Audits in CI; pin Actions if added | SEC-INFO-001 |
| T-16 Disclosure | Stolen laptop | Offline Access DB / connector host | OS account + Credential Manager scope | connector README/credentials | Med | High | Medium | Host hardening; disk encryption | Ops UTV |

## Privileged operations requiring stronger assurance

- Bootstrap admin CLI
- User activate/deactivate and role assignment
- Role permission edits
- PSM disposition / closure verification
- CAR approve/close
- Email live delivery enablement
- Alembic migrations on production
- Connector secret generation/rotation

## Human approval / process points (documented)

- Production deploy backup before migrate (`docs/deploy-ubuntu.md`)
- Legacy import `check` / `plan` / `apply` pattern
- Password links issued by administrators (no self-service email reset observed in this review)

## Out-of-scope threat actors for this document

Nation-state supply-chain attacks beyond dependency advisories; physical plant safety instrumented systems; social engineering of helpdesk (noted as limitation).
