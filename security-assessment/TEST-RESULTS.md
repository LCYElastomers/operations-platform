# Test Results

Assessment date: 2026-11-11 · Branch `main` · Commit `bc69037b8029508b84eb7741ebaa8449f620a23f`

## Summary table

| Test ID | Security objective | Test method | Result | Evidence | Finding ID |
| --- | --- | --- | --- | --- | --- |
| AT-01 | Authorization, cookies, config fail-closed | pytest | Pass (42 passed in first run; included in AT-02 aggregate) | `evidence/test-results-auth-ingestion.txt` | — |
| AT-02 | Machine auth + ingestion + authz + config | pytest | Pass (152 passed, exit 0) | `evidence/test-results-auth-ingestion.txt` | — |
| AT-03 | Notifications guards / sanitizer (subset run earlier) | pytest | Pass (140 passed with related files, exit 0) | prior console captured in assessment notes / pytest2 tmp cleaned into narrative | — |
| AT-04 | Ruff lint on auth/core/ingestion | ruff | Pass | `evidence/static-analysis-ruff.txt` | — |
| AT-05 | npm production audit | npm audit | Fail (vulnerabilities reported) | `evidence/dependency-audit.txt`, `dependency-audit-npm.json` | SEC-HIGH-001 |
| AT-06 | SEC-TEST-001..008 | pytest | Pass (exit 0) | `evidence/test-results-security-assessment.txt` | SEC-MED-004 documented by SEC-TEST-008 |
| MR-01 | AuthN manual code review | Manual | Controls present; MFA absent | `evidence/authentication-review.txt` | SEC-MED-002 |
| MR-02 | AuthZ manual code review | Manual | Server-side enforcement present | `evidence/authorization-review.txt` | — |
| MR-03 | Configuration / headers | Manual | Partial headers; CSP/HSTS gaps | `evidence/configuration-review.txt` | SEC-MED-001, SEC-LOW-002 |
| MR-04 | Secrets scan (sampled) | Manual + pattern search | No live secrets found in sampled source | `evidence/secret-scan-summary.txt` | — |
| MR-05 | Data protection | Manual | See review; formula injection gap | `evidence/data-protection-review.txt` | SEC-MED-004 |
| MR-06 | Logging / audit | Manual | App audit present; SIEM UTV | `evidence/logging-review.txt` | — |

## Command log (executed)

### AT-02 Auth / ingestion suite

- **Working directory:** `apps/api`
- **Command:** `uv run pytest tests/test_machine_auth.py tests/test_finishing_ingestion.py tests/test_authorization.py tests/test_config.py -q --tb=line`
- **Exit code:** 0
- **Summary:** 152 passed in 4.32s
- **Demonstrates:** Unit/integration-without-DB coverage for CSRF, anonymous denial, cookie flags, production config refusals, connector auth behaviors, ingestion disabled default (as covered by those modules).
- **Does not demonstrate:** Production deployment security; full DB-backed session lifecycle (see `test_auth_database.py` not run here).

### AT-04 Ruff

- **Command:** `uv run ruff check app/core app/auth app/quality/moisture/ingestion_router.py --output-format=concise`
- **Exit code:** 0
- **Demonstrates:** Selected packages pass ruff rules including security-oriented `S` selections configured in `pyproject.toml`.
- **Does not demonstrate:** Absence of all security defects.

### AT-05 npm audit

- **Working directory:** `apps/web`
- **Command:** `npm audit --omit=dev --json`
- **Exit code:** 1
- **Summary:** `next@16.3.8` reported with critical/high advisories; fixAvailable `16.4.6`
- **Demonstrates:** Installed production dependency set matches known advisory ranges.
- **Does not demonstrate:** That each advisory is exploitable in this application’s configuration (manual validation required; see FINDINGS-REGISTER).

### AT-06 Security assessment tests

- **Command:** `uv run pytest tests/test_security_assessment.py -v --tb=short`
- **Exit code:** 0
- **Demonstrates:** Regression coverage for key fail-closed and auth properties; documents current Excel formula pass-through.
- **Does not demonstrate:** Remediation of SEC-MED-004 (test asserts current behavior).

## Tests not run

See `SECURITY-TEST-PLAN.md` recommended tests RT-01..RT-10.

## Interpretation

Passing unit tests increase confidence in specific coded controls. They are not a penetration test, compliance certification, or proof that production is correctly configured.
