# Executive Summary

## Application purpose

The Operations Platform is an internal web system used to manage plant quality and safety operations (including moisture/finishing data, corrective actions, cost of quality, incidents, observations, PSM workflows, assignments, reporting, and administration). A Windows connector can send finishing measurements into the platform.

## Assessment purpose

This engagement was a **read-only, evidence-based security assessment** of the source repository and safe local automated checks. It supports internal management review and external auditor inquiry. It is **not** a certification, compliance attestation, or guarantee of security.

## Assessment date and identity

| Item | Value |
| --- | --- |
| Date | 2026-11-11 |
| Branch | `main` |
| Commit | `bc69037b8029508b84eb7741ebaa8449f620a23f` |
| Scope | Repository source, configuration examples, container definitions, dependency manifests, existing tests, and newly added non-destructive security unit tests |

## Methods used

- Repository discovery and architecture inventory
- Manual secure-code review of authentication, authorization, ingestion, secrets handling, headers, uploads, exports, and deploy docs
- Existing automated tests (pytest, ruff) and `npm audit`
- New regression tests in `apps/api/tests/test_security_assessment.py`
- Sampled secret-pattern review (no dedicated secret-scanning product installed)

## Overall security posture

Within the tested scope, the platform shows **deliberate security engineering** for an internal operations system: strong password hashing, hardened session cookies, CSRF protections, permission-based server-side authorization, fail-closed production configuration checks, container hardening, and careful machine-connector authentication using secret digests.

The assessment also identified **actionable gaps**, chiefly an outdated Next.js dependency with published advisories, missing browser Content-Security-Policy, no multi-factor authentication, limited rate limiting in application code, and spreadsheet export formula handling that should be hardened.

**No critical findings were identified within the tested scope. This does not guarantee that undiscovered vulnerabilities are absent.**

## Positive controls observed

- Argon2id password hashing; session and reset tokens stored only as hashes
- HttpOnly / Secure / SameSite session cookies with `__Host-` prefix when Secure
- CSRF header requirement; CORS not opened on the API
- Production refuses insecure cookies, fixture moisture data, and unauthenticated ingestion
- Fine-grained permissions enforced in the API (UI checks are not the control)
- Docker: non-root, read-only root filesystem, dropped capabilities, localhost port publish
- Email HTML sanitization; tests that secrets are not stored or logged inappropriately
- Extensive existing automated tests around auth and ingestion

## Findings by severity

| Severity | Count |
| --- | --- |
| Critical | 0 |
| High | 1 |
| Medium | 4 |
| Low | 2 |
| Informational | 2 |

## Most important risks

1. **Next.js 16.3.8 is in a published advisory range** (SEC-HIGH-001). Highest-impact exploit paths appear unused in this codebase, but the package should still be upgraded promptly.
2. **Privileged accounts rely on passwords without MFA** (SEC-MED-002).
3. **Missing CSP and uncertain edge rate-limit/HSTS configuration** increase reliance on perfect application code and correctly configured infrastructure (SEC-MED-001, SEC-MED-003, SEC-LOW-002).
4. **Excel exports may pass through formula-like text** (SEC-MED-004).

## Important limitations

- No production system access; no cloud console; no live penetration test
- No verification of Nginx, firewall, database encryption, or IdP settings
- Python vulnerability scanner (`pip-audit`) and full git secret forensic tools were not installed
- Database-backed auth tests requiring disposable PostgreSQL were not run in this pass

## Immediate actions

1. Upgrade Next.js to a patched release and redeploy the web service.
2. Confirm production environment variables enforce secure defaults.
3. Correct the outdated “skeleton only” README statement for auditor clarity.

## Management decisions needed

- Mandate timeline for MFA on administrator accounts
- Accept or restrict macro-capable document uploads in PSM
- Fund CI security scanning and, if desired, an independent penetration test

## Overall conclusion

The codebase reflects a **security-aware design** for authentication, authorization, and deployment hardening. Remaining work is primarily **dependency hygiene, defense-in-depth browser and edge controls, identity hardening (MFA), and export/upload hardening**. Treating the listed remediations as a tracked program will improve assurance for management and auditors without implying residual risk is zero.
