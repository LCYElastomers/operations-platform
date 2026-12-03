# Remediation Plan

Assessment date: 2026-11-11 · Branch `main` · Commit `bc69037b8029508b84eb7741ebaa8449f620a23f`

Assumptions: one engineering pair available part-time; production changes follow `docs/deploy-ubuntu.md` with backup; no emergency incident currently declared.

## 1. Immediate actions (0–7 days)

| Action ID | Related finding | Recommended action | Reason | Risk reduced | Proposed owner | Dependencies | Operational caution | Estimated effort | Target timeframe | Verification method | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ACT-001 | SEC-HIGH-001 | Upgrade Next.js (and eslint-config-next) to patched release ≥16.4.6; rebuild web image; redeploy | Remove known advisory range | Supply-chain / RCE-DoS exposure | Web eng | npm lockfile update; QA smoke | Follow normal deploy; do not skip backup if DB migrate also shipping | 0.5–1 day | 0–7 days | `npm audit --omit=dev`; smoke sign-in | Open |
| ACT-002 | SEC-HIGH-001 / ops | Confirm production `ENVIRONMENT=production`, `INGESTION_AUTH_MODE=connector` or `disabled`, `SESSION_COOKIE_SECURE=true` | Ensure fail-closed settings active | Misconfig | Ops | Host `.env` access | Do not paste secrets into tickets | 1–2 hours | 0–7 days | Readiness + config review (redacted) | Open |
| ACT-003 | SEC-INFO-002 | Correct README skeleton statement | Accurate scope for auditors | Governance | Docs owner | None | None | 1 hour | 0–7 days | Peer doc review | Open |

## 2. Near-term actions (8–30 days)

| Action ID | Related finding | Recommended action | Reason | Risk reduced | Proposed owner | Dependencies | Operational caution | Estimated effort | Target timeframe | Verification method | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ACT-010 | SEC-MED-004 | Neutralize Excel formula prefixes; flip SEC-TEST-008 | Prevent spreadsheet injection | Integrity on analyst PCs | API eng | Export regression | Retest downloads | 0.5 day | 8–30 days | pytest + sample xlsx | Open |
| ACT-011 | SEC-MED-001 | Add CSP (Report-Only then enforce) | XSS containment | XSS blast radius | Web eng | Next.js CSP guidance | Watch for broken scripts | 2–4 days | 8–30 days | Header checks | Open |
| ACT-012 | SEC-LOW-002 | Verify/set HSTS on Nginx | HTTPS enforcement | Transport | Infra | Nginx access | Correct max-age | 0.5 day | 8–30 days | `curl -I` staging | Open |
| ACT-013 | SEC-MED-003 | Rate-limit `/api/v1/auth/sign-in` (and consider costly routes) at proxy and/or app | Reduce spraying / abuse | Auth abuse | Infra + API | Proxy config | Avoid locking out NAT users unfairly | 1–3 days | 8–30 days | Lab 429 test | Open |
| ACT-014 | SEC-INFO-001 | Add CI: pytest, ruff, vitest, npm audit, secret scan | Continuous detection | Regression | Eng mgr | GitHub/Azure DevOps | Pin action versions | 2–5 days | 8–30 days | Green pipeline on PR | Open |

## 3. Planned improvements (31–90 days)

| Action ID | Related finding | Recommended action | Reason | Risk reduced | Proposed owner | Dependencies | Operational caution | Estimated effort | Target timeframe | Verification method | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ACT-020 | SEC-MED-002 | Design/implement MFA for ADMIN (+ privileged roles) | Stolen password resistance | Account takeover | Product + eng | UX, recovery process | Account recovery is high-risk | 3–6 weeks | 31–90 days | MFA challenge tests | Open |
| ACT-021 | SEC-LOW-001 | Tighten attachment policy and/or add malware scanning | Malware via trusted app | Endpoint compromise | PSM + SecOps | AV vendor | False positives on evidence | 2–4 weeks | 31–90 days | EICAR lab | Open |
| ACT-022 | CTRL-AUTHZ-04 | Expand disposable-DB IDOR/authorization matrix tests | Catch object-level gaps | PrivEsc / IDOR | API eng | Test DB automation | Use disposable DB only | 1–2 weeks | 31–90 days | pytest disposable suite | Open |
| ACT-023 | SBOM | Generate CycloneDX on release | Auditor SBOM need | Supply chain visibility | Eng | Tooling approval | Keep artifacts out of public if sensitive | 2–3 days | 31–90 days | SBOM file in release | Open |

## 4. Longer-term (>90 days)

| Action ID | Related finding | Recommended action | Reason | Risk reduced | Proposed owner | Dependencies | Estimated effort | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ACT-030 | SEC-MED-002 | Evaluate enterprise SSO (OIDC) with IdP MFA | Centralize identity | Credential sprawl | IT + Product | IdP project | Large | Open |
| ACT-031 | Logging | SIEM integration + alerting on auth lockouts / admin changes | Detect abuse | Detection gap | SecOps | Log shipping | Medium | Open |
| ACT-032 | Connector | Formal connector host hardening standard (disk encryption, least privilege Windows service account) | Protect Access sync | Host compromise | IT | Windows baselines | Medium | Open |

## 5. Accepted or deferred risks

None formally accepted by management at assessment time. Candidates after discussion:

- Residual Next.js risk after upgrade (future advisories) — accept with continuous audit.
- Macro-enabled attachments if business-required — accept with compensating AV/user training.

## 6. Items requiring management decision

- Whether MFA is mandatory before next audit cycle (ACT-020).
- Whether Office/ZIP uploads remain in scope for PSM (ACT-021).
- Investment in CI/CD on the git host (ACT-014).
- Whether formal penetration test is commissioned (outside this assessment).

## 7. Items requiring external involvement

| Item | Party |
| --- | --- |
| PostgreSQL encryption, role grants, backups | DBA / infra |
| Nginx TLS, HSTS, rate limits | Platform / network |
| Windows connector hosts | Desktop / OT IT |
| Legal/privacy classification of safety/HR-adjacent data | Legal / compliance |
| Resend/SMTP vendor controls | Vendor management |
