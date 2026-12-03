# Findings Register

| Field | Value |
| --- | --- |
| Assessment date | 2026-11-11 |
| Branch / commit | `main` / `bc69037b8029508b84eb7741ebaa8449f620a23f` |
| Totals | Critical 0 · High 1 · Medium 4 · Low 2 · Informational 2 |

---

## SEC-HIGH-001 — Next.js runtime package within published advisory range

| Field | Content |
| --- | --- |
| Severity | HIGH |
| Validation status | Confirmed (vulnerable version installed); exploitability of specific RCE paths **Likely mitigated** by unused features |
| CWE | CWE-1035 (related advisories include CWE-502, CWE-770, CWE-1395) |
| OWASP | A06:2021 Vulnerable and Outdated Components |
| Affected component | `apps/web` Next.js dependency |
| Affected file / lines | `apps/web/package.json` (next `16.3.8`); installed `node_modules/next` version `16.3.8` |
| Plain-language description | The web front end uses a Next.js version that npm audit reports as affected by multiple security advisories. Fixed releases start at 16.4.6. |
| Technical description | `npm audit --omit=dev` reported advisories GHSA-2464-fhr4-w9xw (Image Optimization SVG RCE), GHSA-p3m5-59mp-jv5r (Server Actions DoS), GHSA-673q-mjm6-r5xr (`use cache` typed-array RCE) for `>=16.0.0 <=16.4.0`. Manual review found no `use server` / `use cache` usage and no `images.dangerouslyAllowSVG`. Residual risk remains because the installed package is still in the advisory range and Next internals may expose adjacent attack surface. |
| Evidence | `evidence/dependency-audit.txt`, `evidence/dependency-audit-npm.json` |
| Reproduction / verification | From `apps/web`: `npm audit --omit=dev`; confirm `node_modules/next/package.json` version `16.3.8`. |
| Preconditions | Running the web application built from this dependency set |
| Likely attack / failure scenario | Attacker triggers a vulnerable Next.js code path on the internet-facing or intranet-facing web service; impact ranges from DoS to RCE depending on feature exposure. |
| Business impact | Service outage or host compromise of the web container; potential pivot to API via internal network. |
| Existing mitigating controls | Feature flags for SVG images not enabled; no observed Server Actions / `use cache`; containers non-root and hardened; ports bound to localhost in Compose. |
| Likelihood | Medium (version confirmed vulnerable; highest-impact paths appear unused) |
| Recommended remediation | Upgrade `next` and `eslint-config-next` to a fixed release (`16.4.6` or later current patched), re-run `npm audit`, rebuild images, redeploy. |
| Suggested owner | Web / platform engineering |
| Suggested priority | Immediate (0–7 days) |
| Estimated remediation complexity | Low |
| Verification test after remediation | `npm audit --omit=dev` clean for next; smoke build/start; regression vitest |
| Residual risk | Other future advisories; transitive deps |
| Related findings | SEC-INFO-001 |
| Auditor note | Scanner result validated against code usage; severity set to HIGH (not CRITICAL) because primary RCE preconditions were not observed in application source. |
| Limitations | Runtime exploit confirmation was not performed (policy: non-destructive, no attack on live services). |
| CVSS | CVSS not assigned due to insufficient runtime exploit confirmation; upstream advisories exist with incomplete CVSS in npm metadata (score 0 / null in audit JSON). |

---

## SEC-MED-001 — Content-Security-Policy not set by the web application

| Field | Content |
| --- | --- |
| Severity | MEDIUM |
| Validation status | Confirmed |
| CWE | CWE-693 / CWE-1021 |
| OWASP | A05:2021 Security Misconfiguration; XSS defense-in-depth |
| Affected component | Next.js security headers |
| Affected file / lines | `apps/web/next.config.ts` lines 7–15, 44–46 |
| Plain-language description | The application sets several useful browser security headers but does not define a Content-Security-Policy, which helps limit damage if a cross-site scripting bug appears. |
| Technical description | `securityHeaders` includes `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, and `Permissions-Policy`. No `Content-Security-Policy` (or Report-Only) header is configured. FastAPI does not add CSP either. |
| Evidence | `evidence/configuration-review.txt`; source `next.config.ts` |
| Reproduction | Inspect `next.config.ts` `headers()`; observe absence of CSP. |
| Preconditions | User loads web UI |
| Likely attack / failure scenario | If an XSS sink is introduced (for example unsafe HTML rendering), lack of CSP removes an important containment control. |
| Business impact | Increased blast radius of XSS leading to session abuse (cookie is HttpOnly, so impact is more toward forced actions via CSRF header forgery from script on origin). |
| Existing mitigating controls | HttpOnly session cookie; CSRF header requirement; nh3 for email HTML; React default escaping |
| Likelihood | Medium (requires an XSS bug) |
| Recommended remediation | Add a strict CSP appropriate for Next.js (start with Report-Only), including `default-src 'self'` and careful `script-src` for Next requirements. |
| Suggested owner | Web engineering |
| Suggested priority | Near-term (8–30 days) |
| Estimated remediation complexity | Medium |
| Verification test after remediation | Automated header assertion in web tests or deploy smoke check |
| Residual risk | CSP bypasses; inline script needs |
| Related findings | SEC-LOW-002 |
| Auditor note | This is defense-in-depth; not a demonstrated XSS vulnerability by itself. |
| Limitations | Production reverse proxy might add CSP; **Unable to verify** outside repository. |
| CVSS | CVSS not assigned due to insufficient runtime or deployment evidence. |

---

## SEC-MED-002 — No multi-factor authentication for interactive users

| Field | Content |
| --- | --- |
| Severity | MEDIUM |
| Validation status | Confirmed (feature absent) |
| CWE | CWE-308 |
| OWASP | A07:2021 Identification and Authentication Failures |
| Affected component | Interactive authentication |
| Affected file / lines | `apps/api/app/auth/` (password + session only); no TOTP/WebAuthn modules found |
| Plain-language description | Sign-in uses email and password only. Administrators and other privileged users cannot be required to use a second factor. |
| Technical description | Auth service implements password verify, lockout, and sessions. No MFA enrollment, challenge, or step-up reauthentication for sensitive admin actions was found. |
| Evidence | `evidence/authentication-review.txt`; auth package inventory |
| Reproduction | Code search for totp/webauthn/mfa/2fa returned no implementation. |
| Preconditions | Attacker obtains a valid password (phishing, reuse, malware) |
| Likely attack / failure scenario | Account takeover of ADMIN or safety/quality admins using stolen password alone. |
| Business impact | Unauthorized access to safety/quality records and user administration. |
| Existing mitigating controls | Argon2id; lockout; session idle/absolute limits; password policy; HttpOnly cookies; HTTPS-required secure cookie in production |
| Likelihood | Medium |
| Recommended remediation | Plan MFA (preferably WebAuthn or TOTP) at least for ADMIN and other high-privilege roles; consider step-up auth for role changes. |
| Suggested owner | Product + platform engineering; identity stakeholders |
| Suggested priority | Planned (31–90 days) unless policy requires sooner |
| Estimated remediation complexity | High |
| Verification test after remediation | MFA challenge required for privileged role before admin API success |
| Residual risk | MFA fatigue / recovery flows |
| Related findings | SEC-MED-003 |
| Auditor note | Absence of MFA is a control gap relative to many auditor expectations for privileged access; exploitability depends on credential theft. |
| Limitations | Organizational SSO/MFA outside the app was not reviewed. |
| CVSS | CVSS not assigned due to insufficient runtime or deployment evidence. |

---

## SEC-MED-003 — No general API rate limiting beyond per-account login lockout

| Field | Content |
| --- | --- |
| Severity | MEDIUM |
| Validation status | Confirmed (control absent in application code) |
| CWE | CWE-770 |
| OWASP | API4:2023 Unrestricted Resource Consumption; A07 auth |
| Affected component | API edge / auth |
| Affected file / lines | No rate-limit middleware under `apps/api/app`; lockout only in `auth/service.py` |
| Plain-language description | Failed sign-ins lock an account after several tries, but the API does not implement broader request rate limiting (per IP or per route). |
| Technical description | Login lockout is account-scoped. Password spraying across many emails, or expensive endpoint abuse, is not throttled in application code. Reverse-proxy rate limits were not verifiable from the repository. |
| Evidence | Grep for rate limit/throttl in API; `evidence/authentication-review.txt` |
| Reproduction | Search codebase; review `sign_in` lockout only. |
| Preconditions | Network reachability to auth or expensive endpoints |
| Likely attack / failure scenario | Credential spraying across accounts; resource exhaustion on heavy report/import endpoints. |
| Business impact | Account compromise attempts; availability degradation. |
| Existing mitigating controls | Account lockout; Compose localhost bind; production expected behind Nginx |
| Likelihood | Medium |
| Recommended remediation | Enforce rate limits at reverse proxy and/or add application limits on `/auth/sign-in` and costly routes; monitor failures. |
| Suggested owner | Platform / infrastructure |
| Suggested priority | Near-term (8–30 days) |
| Estimated remediation complexity | Medium |
| Verification test after remediation | Controlled local test showing 429 after threshold (in approved lab) |
| Residual risk | Distributed spraying |
| Related findings | SEC-MED-002 |
| Auditor note | Do not treat missing app rate limit as confirmed remote exploit without knowing edge controls. |
| Limitations | Production Nginx/WAF configuration **Unable to verify**. |
| CVSS | CVSS not assigned due to insufficient runtime or deployment evidence. |

---

## SEC-MED-004 — Excel export text cells do not neutralize spreadsheet formulas

| Field | Content |
| --- | --- |
| Severity | MEDIUM |
| Validation status | Confirmed (behavior); exploitability **Potential** depending on export content |
| CWE | CWE-1236 |
| OWASP | A03:2021 Injection |
| Affected component | Report Excel renderer |
| Affected file / lines | `apps/api/app/reports/excel.py` `_cell_value` / `_write_row` (approx. lines 32–53) |
| Plain-language description | When the system exports Excel files, text values that begin with characters such as `=` are written as-is. Spreadsheet software may treat them as formulas when a user opens the file. |
| Technical description | `_cell_value` returns text values unchanged. Numeric types are typed, which is good, but user-influenced text fields can carry formula payloads into `.xlsx` downloads. |
| Evidence | SEC-TEST-008 in `apps/api/tests/test_security_assessment.py`; source `excel.py` |
| Reproduction | `uv run pytest tests/test_security_assessment.py::test_sec_008_excel_text_cells_currently_pass_formula_prefix -q` |
| Preconditions | Attacker can store formula-like text in an exported field; victim opens export in Excel with formulas enabled |
| Likely attack / failure scenario | Stored formula executes when analyst opens export (classic spreadsheet injection). |
| Business impact | Client-side code execution / data exfiltration on the analyst workstation (Excel security model dependent). |
| Existing mitigating controls | AuthZ on export endpoints; typed numeric cells |
| Likelihood | Low–Medium |
| Recommended remediation | Prefix dangerous text (`=+-@`) with `'` or export as text with explicit neutralization; add regression test flipping SEC-TEST-008 expectation. |
| Suggested owner | API / reporting |
| Suggested priority | Near-term (8–30 days) |
| Estimated remediation complexity | Low |
| Verification test after remediation | Update SEC-TEST-008 to expect neutralized output; sample export open test |
| Residual risk | CSV paths if added later |
| Related findings | None |
| Auditor note | Test currently documents unsafe pass-through intentionally until remediated. |
| Limitations | Not all export field sources traced to untrusted input in this assessment. |
| CVSS | CVSS v3.1 hypothetical network-adjacent user interaction; not scored formally without exploit demo. |

---

## SEC-LOW-001 — PSM attachments allow Office macros and ZIP without malware scanning

| Field | Content |
| --- | --- |
| Severity | LOW |
| Validation status | Confirmed |
| CWE | CWE-434 |
| OWASP | A04:2021 Insecure Design / file upload |
| Affected component | PSM attachments |
| Affected file / lines | `apps/api/app/safety/psm/reference.py` `ATTACHMENT_EXTENSIONS` (approx. 93–113); `service.safe_file_name` / `add_attachment` |
| Plain-language description | Users with permission can upload Office documents and ZIP archives. The system checks size and extension and stores the file in the database, but it does not scan for malware or block macro-enabled formats specifically. |
| Technical description | Allowlist includes `.doc`, `.xls`, `.ppt`, `.msg`, `.zip`, etc. Content is stored as BYTEA (not extracted for ZIP in attachment path). Downloads require authorization. No AV/CDR integration observed. |
| Evidence | `reference.py`; `evidence/data-protection-review.txt` |
| Reproduction | Review allowlist; confirm no scanner hooks in `add_attachment`. |
| Preconditions | Authenticated user with upload permission; victim downloads and opens file |
| Likely attack / failure scenario | Malicious document distributed through trusted internal application. |
| Business impact | Endpoint malware; trust abuse |
| Existing mitigating controls | AuthZ; extension allowlist; 10 MB limit; path basename sanitization; SHA-256 recorded; ZIP not auto-extracted on upload path reviewed |
| Likelihood | Low–Medium |
| Recommended remediation | Restrict high-risk types if business allows; add malware scanning; consider converting to PDF; warn users. |
| Suggested owner | PSM product + security ops |
| Suggested priority | Planned (31–90 days) |
| Estimated remediation complexity | Medium–High (if AV integration) |
| Verification test after remediation | Reject or quarantine EICAR in lab; type policy tests |
| Residual risk | Zero-days in parsers (PHA xlsx import is a separate parse path) |
| Related findings | None |
| Auditor note | Distinguish storage-only ZIP from archive extraction (zip-slip); extraction not observed for attachments. |
| Limitations | PHA import parsing risks not fully fuzzed. |
| CVSS | CVSS not assigned due to insufficient runtime or deployment evidence. |

---

## SEC-LOW-002 — HTTP Strict-Transport-Security not set in application headers

| Field | Content |
| --- | --- |
| Severity | LOW |
| Validation status | Confirmed absent in app; production edge **Unable to verify** |
| CWE | CWE-319 |
| OWASP | A02:2021 Cryptographic Failures / A05 misconfiguration |
| Affected component | Web response headers |
| Affected file / lines | `apps/web/next.config.ts` securityHeaders |
| Plain-language description | The app does not send HSTS. If production relies only on application headers, browsers will not remember to force HTTPS. |
| Technical description | HSTS is commonly applied at the TLS-terminating reverse proxy. Repository deploy docs mention Nginx but do not include its config. |
| Evidence | `next.config.ts`; `docs/deploy-ubuntu.md` |
| Reproduction | Inspect headers config; note no `Strict-Transport-Security`. |
| Preconditions | User first visits via HTTP or is subject to SSL stripping on a path that reaches the app |
| Likely attack / failure scenario | Cleartext access where TLS is expected but not enforced by browser policy. |
| Business impact | Session cookie risk if Secure cookie somehow bypassed; generally lower if Nginx enforces HTTPS-only. |
| Existing mitigating controls | `SESSION_COOKIE_SECURE` required in production; `__Host-` cookie prefix when secure |
| Likelihood | Low if HTTPS-only edge exists |
| Recommended remediation | Confirm/set HSTS on Nginx; optionally mirror in app for defense in depth. |
| Suggested owner | Infrastructure |
| Suggested priority | Near-term verification (8–30 days) |
| Estimated remediation complexity | Low |
| Verification test after remediation | External header check on staging HTTPS endpoint |
| Residual risk | Misconfigured max-age |
| Related findings | SEC-MED-001 |
| Auditor note | Do not fail production solely on app absence without checking proxy. |
| Limitations | No production/proxy access. |
| CVSS | CVSS not assigned due to insufficient runtime or deployment evidence. |

---

## SEC-INFO-001 — No CI/CD security scanning pipelines in the repository

| Field | Content |
| --- | --- |
| Severity | INFORMATIONAL |
| Validation status | Confirmed |
| CWE | N/A (process) |
| OWASP | A06 supply chain / SSDF support |
| Affected component | Repository automation |
| Affected file / lines | No `.github/workflows/*` found |
| Plain-language description | The repository does not contain GitHub Actions or similar pipelines that would automatically run dependency audits, secret scans, or tests on each change. |
| Technical description | Security relies on local developer commands (`pytest`, `ruff`, `npm audit` manually). Deploy is documented as manual git pull on Ubuntu. |
| Evidence | Glob for workflows; `REPOSITORY-INVENTORY.md` |
| Reproduction | Search `.github/workflows`. |
| Preconditions | N/A |
| Likely attack / failure scenario | Vulnerable dependency or secret could merge without automated detection. |
| Business impact | Delayed detection |
| Existing mitigating controls | Strong local test suite; lockfiles; ruff `S` rules |
| Likelihood | N/A |
| Recommended remediation | Add CI: pytest, ruff, vitest, npm audit, uv/pip-audit, secret scan; protect main branch (process outside repo). |
| Suggested owner | Engineering management |
| Suggested priority | Planned (31–90 days) |
| Estimated remediation complexity | Medium |
| Verification test after remediation | Pipeline evidence on PR |
| Residual risk | CI misconfiguration |
| Related findings | SEC-HIGH-001 |
| Auditor note | Branch protection settings are not visible from the repository alone. |
| Limitations | External CI in another system **Unable to verify**. |
| CVSS | N/A |

---

## SEC-INFO-002 — README introductory text outdated relative to implementation

| Field | Content |
| --- | --- |
| Severity | INFORMATIONAL |
| Validation status | Confirmed |
| CWE | N/A |
| OWASP | N/A |
| Affected component | Documentation |
| Affected file / lines | `README.md` lines 7–8 |
| Plain-language description | The README still says the repository is a skeleton without authentication or modules, but the code implements authentication, modules, and migrations. |
| Technical description | Auditors relying on the README alone would understate system scope and data sensitivity. |
| Evidence | README vs `apps/api/app/api/v1/router.py` and auth package |
| Reproduction | Compare README claim to router includes. |
| Preconditions | N/A |
| Likely attack / failure scenario | Process failure: incomplete risk assessment |
| Business impact | Governance / audit accuracy |
| Existing mitigating controls | Detailed later README sections are accurate |
| Likelihood | N/A |
| Recommended remediation | Update or remove the obsolete skeleton statement. |
| Suggested owner | Documentation owners |
| Suggested priority | Near-term |
| Estimated remediation complexity | Low |
| Verification test after remediation | Doc review |
| Residual risk | None material |
| Related findings | None |
| Auditor note | Treated as documentation integrity, not a software vulnerability. |
| Limitations | None |
| CVSS | N/A |
