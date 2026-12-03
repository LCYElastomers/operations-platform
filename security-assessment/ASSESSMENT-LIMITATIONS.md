# Assessment Limitations

Assessment date: 2026-11-11 · Branch `main` · Commit `bc69037b8029508b84eb7741ebaa8449f620a23f`

Each limitation reduces confidence in related conclusions. Findings still rest on repository evidence where cited.

| Limitation | Effect on confidence |
| --- | --- |
| Source-code-only review (plus local unit tests) | Strong for coded controls; weak for runtime misconfiguration |
| No production access | Cannot confirm live ENVIRONMENT, secrets, TLS, or data |
| No cloud-console access | Cloud IAM/network controls not evaluated |
| No identity-provider configuration access | External MFA/SSO compensating controls unknown |
| No firewall or reverse-proxy configuration access | HSTS, rate limits, WAF Unable to verify |
| No database server configuration access | Encryption at rest, role grants, auditing Unable to verify |
| No runtime penetration test | Exploitability often rated Potential/Likely rather than proven |
| No destructive testing | No confirmation of fail-over under corruption/deletion attacks |
| No load testing | Availability controls not stress-validated |
| No social-engineering testing | Human processes untested |
| No physical security review | Plant/workstation physical access out of scope |
| No legal compliance determination | Not a GDPR/HIPAA/etc. opinion |
| No formal privacy assessment | Data classification is technical observation only |
| No independent code-signing verification | Container/image signatures not verified |
| No external vendor assessment | Resend/SMTP/Access stack vendors not audited |
| Missing disposable PostgreSQL run in this pass | DB-backed auth/session tests not re-executed here |
| pip-audit / OSV not installed | Python advisory coverage incomplete |
| gitleaks/trufflehog not installed | Secret history review was sampled, not forensic |
| Incomplete git history review | Only sampled; not full blob scanning |
| Generated/third-party minified assets | `node_modules` advisories via audit, not line-by-line review |
| Mobile N/A; Desktop UI N/A | Marked Not Applicable — Windows connector reviewed as agent |
| Assessment artifacts only may dirty working tree | Temp files cleaned into `security-assessment/`; verify `git status` |

## How to raise confidence later

1. Staging HTTPS header and TLS review
2. Disposable-DB full pytest including `test_auth_database.py`
3. Approved pip-audit + npm audit in CI
4. Full secret-history scan
5. Independent penetration test under rules of engagement
6. Evidence pack from DBA/infra for encryption, backups, and Nginx
