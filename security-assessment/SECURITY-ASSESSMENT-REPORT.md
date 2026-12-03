# Security Assessment Report — Operations Platform

## 1. Document control

| Field | Value |
| --- | --- |
| Document title | Operations Platform Security Assessment Report |
| Version | 1.0 |
| Assessment date | 2026-11-11 |
| Repository | operations-platform |
| Branch | `main` |
| Commit | `bc69037b8029508b84eb7741ebaa8449f620a23f` |
| Classification | Internal — security assessment |
| Assessment type | Read-only repository assessment with non-destructive local tests |
| Authors | Automated senior application security assessment (Cursor agent) under management direction |
| Related artifacts | All files under `security-assessment/` |

This report does **not** certify the application as secure, compliant, or free of vulnerabilities.

## 2. Executive overview

See `EXECUTIVE-SUMMARY.md` for the management-facing narrative. In brief: the platform implements many strong application security controls for authentication, authorization, and containerized deployment. The highest-priority remediation is upgrading Next.js out of a published advisory range. Additional medium findings cover MFA, CSP, rate limiting, and Excel formula handling.

## 3. Application overview

Modular internal operations platform (Quality, Safety/PSM, assignments, notifications, admin). Stack: Next.js web, FastAPI API, host-managed PostgreSQL, Docker Compose deploy on Ubuntu, Windows Access finishing connector. Details: `REPOSITORY-INVENTORY.md`.

## 4. Assessment objectives

Objectives matched the engagement charter: inventory the system; identify boundaries and threats; review security weaknesses; run safe automated tests; create repeatable security tests; document evidence; produce auditor-friendly outputs; separate passes, fails, N/A, and unable-to-verify items; avoid security claims beyond evidence.

## 5. Scope

- Source code under `apps/web`, `apps/api`, `connectors/access-finishing-sync`
- `compose.yml`, Dockerfiles, `.env.example`, deploy documentation
- Dependency lockfiles and `npm audit`
- Existing unit tests and new `tests/test_security_assessment.py`
- Sampled secret-pattern review

## 6. Out-of-scope items

- Production hosts, live data, and real credentials
- Destructive, DoS, brute-force, or exploit PoC testing
- Legal/privacy compliance opinions
- Vendor audits and physical security
- Installing unapproved global security scanners

## 7. Assessment standards and references

Used as **guidance** where applicable (not a formal certification mapping):

- NIST SSDF (SP 800-218)
- OWASP ASVS (selected)
- OWASP Top 10 (2021)
- OWASP API Security Top 10 (2023)
- CIS Controls (selected conceptual mapping)
- CWE classifications on findings
- Vendor guidance for FastAPI/Next.js/Docker where relevant

**Not applicable:** OWASP Mobile Application Security (no mobile app). OWASP Desktop Application Security for Electron/Tauri (not used); Windows connector reviewed under local agent / credential-store practices instead.

## 8. Assessment methodology

1. Discovery and inventory  
2. Data classification observations  
3. Threat modeling (STRIDE-informed)  
4. Domain security reviews (authN/Z, API, web, DB, secrets, crypto, logging, files, supply chain, CI/CD, config, privacy, resilience, legacy)  
5. Automated non-destructive tests  
6. Creation of security regression tests  
7. Finding validation and severity assignment  
8. Remediation planning and QC across artifacts  

## 9. Repository and architecture summary

Browser → Next.js (`apps/web`, security headers + `/api` rewrite) → FastAPI (`apps/api`) → PostgreSQL. Connector → HTTPS API with bearer secret. Compose hardens containers and publishes ports on `127.0.0.1`. Production expects Nginx in front (config not in repo).

## 10. Data classification observations

Practical repository-level classification (not a legal determination):

| Observed data type | Source | Storage | Transmission | Likely sensitivity | Existing protection | Verification | Open question |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Account emails, names, password hashes | Auth module | PostgreSQL `core.users` | HTTPS assumed | Auth / confidential | Argon2id; authz | Code | Prod TLS? |
| Session tokens | Auth | Cookie + hash in DB | HTTPS assumed | Auth | HttpOnly Secure cookie | Code+tests | — |
| Safety incidents / PSM | Safety modules | PostgreSQL `safety` | App/API | Confidential / safety | Permissions + audit | Code | Retention policy? |
| Quality CAR / cost | Quality modules | PostgreSQL `quality` | App/API | Confidential / financial-adjacent | Permissions | Code | — |
| Finishing measurements | Connector/ingestion | PostgreSQL | Connector HTTPS | Operational | Machine auth | Code | Connector host hardening? |
| Email templates / outbox | Notifications | PostgreSQL | Resend/SMTP | Internal + recipient PII | Sanitizer; secrets in env | Code+tests | — |
| PSM attachments | Uploads | PostgreSQL BYTEA | Download API | Confidential | Authz; allowlist | Code | Malware risk |
| Exports Excel/PDF | Reports | Ephemeral download | Browser | Confidential | Authz; **formula gap** | Code | — |
| Logs / audit events | App | Logs + `core.audit_events` | Ops pipeline UTV | Internal | Avoid secrets in logs | Code | SIEM? |
| Access DB on Windows | Legacy source | Local Access file | Connector read | Operational | Host controls UTV | Docs | Encryption? |

## 11. Threat model summary

See `THREAT-MODEL.md`. Primary plausible threats: credential theft without MFA, dependency RCE/DoS in web tier, misconfigured production env, spreadsheet injection via exports, malware via trusted uploads, connector host compromise.

## 12. Tests performed

See `SECURITY-TEST-PLAN.md` and `TEST-RESULTS.md`.

## 13. Test results

| Test ID | Security objective | Test method | Result | Evidence | Finding ID |
| --- | --- | --- | --- | --- | --- |
| AT-02 | AuthZ/authN/ingestion controls | pytest | Pass (152) | `evidence/test-results-auth-ingestion.txt` | — |
| AT-04 | Ruff security lint subset | ruff | Pass | `evidence/static-analysis-ruff.txt` | — |
| AT-05 | npm production advisories | npm audit | Fail | `evidence/dependency-audit.txt` | SEC-HIGH-001 |
| AT-06 | Security regression tests | pytest | Pass | `evidence/test-results-security-assessment.txt` | SEC-MED-004 (documented) |
| MR-* | Manual domain reviews | Code review | Mixed | `evidence/*-review.txt` | Multiple |

Passing tests demonstrate specific coded behaviors only.

## 14. Security control results

Full matrix: `SECURITY-CONTROL-MATRIX.md`.

| Result | Count |
| --- | --- |
| Pass | 28 |
| Pass with observation | 10 |
| Partial | 3 |
| Fail | 7 |
| Not applicable | 2 |
| Not tested | 0 |
| Unable to verify | 6 |

## 15. Findings summary

| Finding ID | Title | Severity | Status | Affected component | Recommended priority |
| --- | --- | --- | --- | --- | --- |
| SEC-HIGH-001 | Next.js within advisory range | HIGH | Confirmed version; exploit paths partially mitigated | `apps/web` | Immediate |
| SEC-MED-001 | Missing Content-Security-Policy | MEDIUM | Confirmed | `next.config.ts` | Near-term |
| SEC-MED-002 | No MFA | MEDIUM | Confirmed | Auth | Planned / policy |
| SEC-MED-003 | No general API rate limiting | MEDIUM | Confirmed in app; edge UTV | API / proxy | Near-term |
| SEC-MED-004 | Excel formula pass-through | MEDIUM | Confirmed behavior | `reports/excel.py` | Near-term |
| SEC-LOW-001 | Office/ZIP uploads without AV | LOW | Confirmed | PSM attachments | Planned |
| SEC-LOW-002 | HSTS not set in app | LOW | Confirmed absent; edge UTV | Web / Nginx | Near-term verify |
| SEC-INFO-001 | No CI security pipelines in repo | INFORMATIONAL | Confirmed | Repository automation | Planned |
| SEC-INFO-002 | README skeleton statement outdated | INFORMATIONAL | Confirmed | README | Immediate docs |

**Totals: Critical 0, High 1, Medium 4, Low 2, Informational 2.**

## 16. Detailed findings

See `FINDINGS-REGISTER.md` for full required fields per finding.

## 17. Positive security practices

- Argon2id; dummy-hash timing consideration; password policy
- Session token hashing; idle and absolute timeouts; revoke on password change
- `__Host-` / Secure / HttpOnly / SameSite=Lax cookies
- CSRF custom header; no permissive CORS
- Permission catalog with server-side enforcement; inactive users lose sessions
- Machine auth digests, constant-time compare, padding, source_system allowlists
- Production validators for insecure defaults
- Compose and Dockerfile hardening; `--no-server-header` on uvicorn
- nh3 HTML sanitization; notification secret handling tests
- Audit event recorder with old/new values
- Ingestion body size limits and careful JSON parsing

## 18. Dependency and supply-chain review

- Lockfiles present for npm and uv
- `npm audit` → SEC-HIGH-001
- Python pip-audit not run; uv export captured
- No CI scanning (SEC-INFO-001)
- Docker base images pinned by major tags (`python:3.13-slim-bookworm`, `node:24-bookworm-slim`); digest pinning not observed
- Formal SBOM not generated (`SBOM-NOTES.md`)

## 19. Authentication and authorization review

See evidence files `authentication-review.txt` and `authorization-review.txt`. Strengths listed above. Gaps: MFA (SEC-MED-002), broader rate limiting (SEC-MED-003), incomplete automated object-level matrix across all modules.

## 20. Data protection review

Transport security assumed at edge (Unable to verify). Password/token hashing strong. Attachment and export controls present with noted gaps (SEC-MED-004, SEC-LOW-001). Database encryption Unable to verify.

## 21. Logging and auditability review

Auth and authorization events logged without secrets. `core.audit_events` supports who/what/when with before/after JSON. Central monitoring Unable to verify. Request correlation IDs not observed as middleware.

## 22. Build and deployment review

Hardened Compose stack and multi-stage Dockerfiles. Deploy runbook emphasizes backup before migrate. No in-repo CI. Branch protection Unable to verify on git host. Production `.env` handling documented as host-local.

## 23. Operational resilience review

Health and readiness endpoints; migration-at-head readiness; email live misconfig fails readiness in production path. Backup/restore documented at process level. No chaos/load testing performed.

## 24. Remediation priorities

Follow `REMEDIATION-PLAN.md`: upgrade Next.js immediately; confirm production secure env; neutralize Excel formulas; CSP; verify HSTS/rate limits; plan MFA and CI.

## 25. Residual risk

After implementing immediate and near-term actions, residual risk remains from: unknown edge misconfigurations, incomplete IDOR automation, future dependency advisories, human credential phishing until MFA, and unassessed connector hosts. Residual risk is **not zero**.

## 26. Limitations

See `ASSESSMENT-LIMITATIONS.md`.

## 27. Conclusion

Within this repository assessment, the Operations Platform demonstrates mature application-layer security patterns for an internal operations system. **No critical findings were identified within the tested scope. This does not guarantee that undiscovered vulnerabilities are absent.** Management should track remediation of the high and medium findings and decide on MFA and CI investment.

## 28. Auditor evidence index

See `AUDITOR-EVIDENCE-INDEX.md`.

## 29. Appendices

| Appendix | Location |
| --- | --- |
| A Executive summary | `EXECUTIVE-SUMMARY.md` |
| B Inventory | `REPOSITORY-INVENTORY.md` |
| C Threat model | `THREAT-MODEL.md` |
| D Control matrix | `SECURITY-CONTROL-MATRIX.md` |
| E Findings register | `FINDINGS-REGISTER.md` |
| F Test plan | `SECURITY-TEST-PLAN.md` |
| G Test results | `TEST-RESULTS.md` |
| H Remediation plan | `REMEDIATION-PLAN.md` |
| I SBOM notes | `SBOM-NOTES.md` |
| J Limitations | `ASSESSMENT-LIMITATIONS.md` |
| K Evidence directory | `evidence/` |
| L New security tests | `apps/api/tests/test_security_assessment.py` |
