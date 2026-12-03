# Auditor Evidence Index

Assessment date: 2026-11-11 · Branch `main` · Commit `bc69037b8029508b84eb7741ebaa8449f620a23f`

Sanitization: no live secrets, connection strings with real passwords, or personal data included. Fixture passwords in tests are placeholders only.

| Evidence ID | Title | Related control | Related finding | Source | Date collected | Collection method | Sanitization | Demonstrates | Limitations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| EVID-001 | Assessment metadata | Document control | — | `evidence/assessment-metadata.txt` | 2026-11-11 | git rev-parse / local clock | None needed | Branch, commit, tool versions | Local clock TZ |
| EVID-002 | Auth/ingestion pytest | CTRL-AUTH-*, CTRL-AUTHZ-*, CTRL-API-01 | — | `evidence/test-results-auth-ingestion.txt` | 2026-11-11 | `uv run pytest ...` | Pass/fail only | 152 tests passed for selected modules | Not full suite; no disposable DB |
| EVID-003 | Security assessment pytest | CTRL-AUTH-01..09, CTRL-INPUT-04 | SEC-MED-004 | `evidence/test-results-security-assessment.txt` | 2026-11-11 | `uv run pytest tests/test_security_assessment.py` | None | SEC-TEST-001..008 pass | SEC-TEST-008 documents gap |
| EVID-004 | Ruff static analysis | CTRL-SUPPLY / code hygiene | — | `evidence/static-analysis-ruff.txt` | 2026-11-11 | `uv run ruff check ...` | None | Targeted packages clean | Not whole monorepo |
| EVID-005 | npm dependency audit | CTRL-SUPPLY-02 | SEC-HIGH-001 | `evidence/dependency-audit.txt`, `dependency-audit-npm.json` | 2026-11-11 | `npm audit --omit=dev` | Advisory text only | next@16.3.8 advisory range | Exploitability needs code review |
| EVID-006 | API uv dependency export | SBOM notes | — | `evidence/sbom-api-uv-export.txt` | 2026-11-11 | `uv export --frozen --no-dev` | No credentials | Runtime package inventory | Not CycloneDX |
| EVID-007 | Secret scan summary | CTRL-SECRET-01..03 | — | `evidence/secret-scan-summary.txt` | 2026-11-11 | Pattern search + review | Redaction policy applied | No live secrets in sampled source | Not gitleaks forensic |
| EVID-008 | Authentication review notes | CTRL-AUTH-* | SEC-MED-002 | `evidence/authentication-review.txt` | 2026-11-11 | Manual code review | None | Auth design summary | No runtime pentest |
| EVID-009 | Authorization review notes | CTRL-AUTHZ-* | — | `evidence/authorization-review.txt` | 2026-11-11 | Manual code review | None | Server-side permission model | IDOR matrix incomplete |
| EVID-010 | Configuration review notes | CTRL-CONFIG-*, CTRL-WEB-* | SEC-MED-001, SEC-LOW-002 | `evidence/configuration-review.txt` | 2026-11-11 | Manual review | None | Defaults and headers | Prod proxy UTV |
| EVID-011 | Data protection review notes | CTRL-CRYPTO-*, CTRL-FILE-* | SEC-MED-004, SEC-LOW-001 | `evidence/data-protection-review.txt` | 2026-11-11 | Manual review | None | Hashing, uploads, exports | DB encryption UTV |
| EVID-012 | Logging review notes | CTRL-LOG-* | — | `evidence/logging-review.txt` | 2026-11-11 | Manual review | None | Audit events design | SIEM UTV |
| EVID-013 | Session cookie implementation | CTRL-AUTH-02 | — | `apps/api/app/auth/sessions.py` | 2026-11-11 | Source | N/A | Cookie flags / hash storage | — |
| EVID-014 | Authorization/CSRF implementation | CTRL-AUTH-07, CTRL-AUTHZ-01 | — | `apps/api/app/core/authorization.py` | 2026-11-11 | Source | N/A | Permission + CSRF header | — |
| EVID-015 | Settings fail-closed validators | CTRL-CONFIG-01 | — | `apps/api/app/core/config.py` | 2026-11-11 | Source | N/A | Production refusals | — |
| EVID-016 | Compose hardening | CTRL-BUILD-01/02 | — | `compose.yml` | 2026-11-11 | Source | N/A | Non-root, read-only, localhost bind | Live host UTV |
| EVID-017 | Web security headers | CTRL-WEB-01 | SEC-MED-001 | `apps/web/next.config.ts` | 2026-11-11 | Source | N/A | Headers present/absent | — |
| EVID-018 | Machine auth digests | CTRL-AUTH-08 | — | `apps/api/app/core/machine_auth.py` | 2026-11-11 | Source | N/A | Digest verify design | — |
| EVID-019 | Env example without secrets | CTRL-SECRET-01 | — | `.env.example` | 2026-11-11 | Source | Empty values | Placeholder quality | — |
| EVID-020 | New security tests source | AT-06 | SEC-MED-004 | `apps/api/tests/test_security_assessment.py` | 2026-11-11 | Created for assessment | Fixture strings only | Repeatable controls tests | — |

## Major conclusions → evidence map

| Conclusion | Evidence IDs |
| --- | --- |
| Strong password and session design | EVID-003, EVID-008, EVID-013 |
| Server-side authorization and CSRF | EVID-002, EVID-009, EVID-014 |
| Production fail-closed settings | EVID-003, EVID-015, EVID-019 |
| Container hardening in Compose | EVID-016 |
| Next.js advisory exposure | EVID-005 |
| MFA absent | EVID-008 |
| CSP absent | EVID-010, EVID-017 |
| Excel formula pass-through | EVID-003, EVID-011, EVID-020 |
| No in-repo CI workflows | Inventory + SEC-INFO-001 |
