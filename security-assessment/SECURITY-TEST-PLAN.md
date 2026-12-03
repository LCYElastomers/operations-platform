# Security Test Plan

Assessment date: 2026-11-11 · Branch `main` · Commit `bc69037b8029508b84eb7741ebaa8449f620a23f`

## Principles

- Prefer existing repository tests and non-destructive local commands.
- Do not attack production, shared databases, or external SaaS with live secrets.
- When a test needs infrastructure credentials or is disruptive, document it as recommended only.

## Automated tests executed in this assessment

| Test ID | Security objective | Method | Command / location | Expected |
| --- | --- | --- | --- | --- |
| AT-01 | AuthZ catalog, CSRF, cookies, argon2 | pytest | `uv run pytest tests/test_authorization.py tests/test_config.py -q` | Pass |
| AT-02 | Machine auth + ingestion defaults | pytest | `uv run pytest tests/test_machine_auth.py tests/test_finishing_ingestion.py ...` | Pass |
| AT-03 | Notification secret/HTML guards | pytest | subset including `test_notifications*.py` | Pass |
| AT-04 | Static lint security rules (ruff S) | ruff | `uv run ruff check app/core app/auth ...` | Pass |
| AT-05 | npm production dependency advisories | npm audit | `npm audit --omit=dev` in `apps/web` | Review findings |
| AT-06 | Assessment regression suite | pytest | `tests/test_security_assessment.py` | Pass |

## New security tests added

File: `apps/api/tests/test_security_assessment.py`

| Test ID | Objective | Threat | Related requirement |
| --- | --- | --- | --- |
| SEC-TEST-001 | Prod refuses insecure session cookie | Cleartext cookie theft | ASVS V3 session |
| SEC-TEST-002 | Prod refuses unauthenticated ingestion | Anonymous writes | API auth |
| SEC-TEST-003 | Argon2id password hashing | Credential disclosure | ASVS V2 |
| SEC-TEST-004 | Cookie flags | XSS/CSRF cookie abuse | ASVS V3 |
| SEC-TEST-005 | Sign-in CSRF header | Login CSRF | ASVS V4 |
| SEC-TEST-006 | Anonymous API denial | Unauthenticated access | API1 |
| SEC-TEST-007 | Digest ≠ secret | Config disclosure | Machine auth |
| SEC-TEST-008 | Document Excel formula pass-through | CWE-1236 | Until remediated |

## Recommended tests not executed (document only)

| Test ID | Reason not executed | Proposed approach |
| --- | --- | --- |
| RT-01 Full `test_auth_database.py` | Requires local PostgreSQL / disposable DB credentials | Use `tests/run_disposable_database.py` in isolated lab |
| RT-02 Live TLS/HSTS/CSP on production URL | No production access | Staging curl -I over HTTPS |
| RT-03 Nginx rate-limit verification | Config not in repo | Review live Nginx + synthetic 429 test in lab |
| RT-04 Penetration test of auth lockout timing | Could lock accounts / looks like attack | Approved lab only |
| RT-05 Dependency exploit PoC for Next advisories | Exploitation prohibited by assessment rules | Upgrade and re-audit instead |
| RT-06 pip-audit / OSV for Python | Tool not installed | `pipx run pip-audit -r <uv export>` in lab |
| RT-07 gitleaks full history | Tool not installed | `gitleaks detect --source .` |
| RT-08 IDOR matrix across all record IDs | Needs seeded DB + role accounts | Expand pytest with disposable DB |
| RT-09 Malware upload EICAR | Needs careful lab + cleanup | Quarantine workflow test |
| RT-10 Load/DoS | Destructive/availability risk | Out of scope |

## Manual review checklist (completed at code level)

- [x] Authentication flows and password storage
- [x] Authorization dependency model
- [x] CSRF and CORS posture
- [x] Ingestion machine auth
- [x] Secrets in examples and settings typing
- [x] Docker Compose hardening
- [x] Web security headers
- [x] Notification HTML sanitization
- [x] Attachment upload controls
- [x] Export formula handling
- [x] Dependency audit (npm); Python export without pip-audit
- [ ] Production IdP / firewall / DB grants (Unable to verify)
