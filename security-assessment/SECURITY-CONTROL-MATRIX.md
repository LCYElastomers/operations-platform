# Security Control Matrix

Assessment date: 2026-11-11 · Branch `main` · Commit `bc69037b8029508b84eb7741ebaa8449f620a23f`

Result values: Pass | Pass with observation | Partial | Fail | Not applicable | Not tested | Unable to verify

| Control ID | Security area | Control objective | Applicability | Review method | Evidence | Result | Finding ID | Confidence | Responsible component | Recommended next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CTRL-AUTH-01 | Authentication | Passwords hashed with modern KDF | Yes | Code + unit test | `credentials.py`; SEC-TEST-003 | Pass | — | High | API auth | Maintain |
| CTRL-AUTH-02 | Authentication | Session cookie hardened | Yes | Code + unit test | `sessions.py`; SEC-TEST-004 | Pass | — | High | API auth | Maintain |
| CTRL-AUTH-03 | Authentication | Production refuses insecure cookies | Yes | Code + unit test | `config.py`; SEC-TEST-001 | Pass | — | High | API config | Maintain |
| CTRL-AUTH-04 | Authentication | Login lockout | Yes | Code review | `service.py` | Pass with observation | SEC-MED-003 | Medium | API auth | Add rate limits |
| CTRL-AUTH-05 | Authentication | Uniform auth failure messages | Yes | Code + tests | `service.py`; auth tests | Pass | — | High | API auth | Maintain |
| CTRL-AUTH-06 | Authentication | MFA for privileged users | Yes | Code search | auth package | Fail | SEC-MED-002 | High | Identity | Plan MFA |
| CTRL-AUTH-07 | Authentication | CSRF protection on cookie auth | Yes | Code + unit test | `authorization.py`; SEC-TEST-005 | Pass | — | High | API authz | Maintain |
| CTRL-AUTH-08 | Authentication | Machine connector auth | Yes | Code + tests | `machine_auth.py`; SEC-TEST-007 | Pass | — | High | Ingestion | Keep connector mode in prod |
| CTRL-AUTH-09 | Authentication | Dev ingestion bypass blocked in prod | Yes | Code + unit test | SEC-TEST-002 | Pass | — | High | Config | Maintain |
| CTRL-AUTHZ-01 | Authorization | Server-side permission checks | Yes | Code + tests | `authorization.py`; `test_authorization.py` | Pass | — | High | API | Maintain |
| CTRL-AUTHZ-02 | Authorization | UI/proxy not sole authz | Yes | Code review | `proxy.ts` | Pass with observation | — | High | Web | Keep documenting |
| CTRL-AUTHZ-03 | Authorization | Admin APIs restricted | Yes | Unit tests | `test_authorization.py` | Pass | — | High | Admin router | Maintain |
| CTRL-AUTHZ-04 | Authorization | Object-level rules | Partial | Spot check modules | module services | Partial | — | Medium | Modules | Expand automated IDOR tests |
| CTRL-INPUT-01 | Input validation | Pydantic/schema validation | Yes | Code review | routers/schemas | Pass with observation | — | Medium | API | Continue |
| CTRL-INPUT-02 | Input validation | SQL injection via ORM | Yes | Code review | SQLAlchemy usage | Pass with observation | — | Medium | API | Keep avoiding raw string SQL |
| CTRL-INPUT-03 | Input validation | XSS in email HTML | Yes | Code + tests | nh3 sanitizer tests | Pass | — | High | Notifications | Maintain |
| CTRL-INPUT-04 | Input validation | Spreadsheet formula injection | Yes | Code + SEC-TEST-008 | `excel.py` | Fail | SEC-MED-004 | High | Reports | Neutralize exports |
| CTRL-INPUT-05 | Input validation | Path traversal on uploads | Yes | Code review | `safe_file_name` | Pass | — | High | PSM | Maintain |
| CTRL-API-01 | API security | Auth on data APIs | Yes | Tests | SEC-TEST-006 | Pass | — | High | API | Maintain |
| CTRL-API-02 | API security | Rate limiting | Yes | Code search | no middleware | Fail | SEC-MED-003 | Medium | Edge/API | Add limits |
| CTRL-API-03 | API security | Request size limits (ingestion) | Yes | Code review | `MAX_BODY_BYTES` | Pass | — | High | Ingestion | Maintain |
| CTRL-API-04 | API security | CORS not wide open | Yes | Code review | no CORSMiddleware | Pass | — | High | API | Maintain |
| CTRL-API-05 | API security | Docs disabled in production | Yes | Code review | `main.py` `docs_enabled` | Pass | — | Medium | API | Confirm prod ENVIRONMENT |
| CTRL-WEB-01 | Web security | Baseline security headers | Yes | Config review | `next.config.ts` | Pass with observation | SEC-MED-001 | High | Web | Add CSP |
| CTRL-WEB-02 | Web security | Clickjacking protection | Yes | Config | X-Frame-Options DENY | Pass | — | High | Web | Maintain |
| CTRL-WEB-03 | Web security | HSTS | Yes | Config | absent in app | Unable to verify | SEC-LOW-002 | Low | Nginx/Web | Verify proxy |
| CTRL-WEB-04 | Web security | CSP | Yes | Config | absent | Fail | SEC-MED-001 | High | Web | Add CSP |
| CTRL-DESKTOP-01 | Connector | Secrets not in source | Yes | Code review | Credential Manager / env | Pass | — | High | Connector | Maintain |
| CTRL-DESKTOP-02 | Connector | Secret object anti-leak | Yes | Tests | `credentials.py` pickle/repr | Pass | — | High | Connector | Maintain |
| CTRL-DB-01 | Database | Parameterized access via ORM | Yes | Code review | SQLAlchemy | Pass with observation | — | Medium | API | Review any `text()` usage |
| CTRL-DB-02 | Database | App DB least privilege | Yes | Docs | README / deploy docs | Unable to verify | — | Low | DBA | Confirm live grants |
| CTRL-DB-03 | Database | Encryption at rest | Yes | Infra | not in repo | Unable to verify | — | Low | Infra | Confirm |
| CTRL-SECRET-01 | Secrets | No live secrets in examples | Yes | File review | `.env.example` | Pass | — | High | Config | Maintain |
| CTRL-SECRET-02 | Secrets | SecretStr / digests | Yes | Code + tests | config/machine_auth | Pass | — | High | API | Maintain |
| CTRL-SECRET-03 | Secrets | History free of leaked secrets | Partial | Sampled scan | `secret-scan-summary.txt` | Partial | — | Low | Repo | Run gitleaks |
| CTRL-CRYPTO-01 | Crypto | Argon2id / secrets module | Yes | Code | credentials/machine_auth | Pass | — | High | API | Maintain |
| CTRL-CRYPTO-02 | Crypto | TLS configuration | Yes | Repo | edge not present | Unable to verify | SEC-LOW-002 | Low | Infra | Verify Nginx TLS |
| CTRL-LOG-01 | Logging | Auth events without secrets | Yes | Code + tests | auth/notification tests | Pass | — | High | API | Maintain |
| CTRL-LOG-02 | Logging | Audit trail for changes | Yes | Code review | `audit/recorder.py` | Pass with observation | — | Medium | API | Coverage matrix |
| CTRL-LOG-03 | Logging | Central monitoring | Yes | Repo | none | Unable to verify | — | Low | Ops | Confirm SIEM |
| CTRL-ERROR-01 | Errors | No credential echo in settings errors | Yes | Unit test | `test_config.py` | Pass | — | High | Config | Maintain |
| CTRL-FILE-01 | Files | Upload allowlist + size | Yes | Code | PSM attachments | Pass with observation | SEC-LOW-001 | High | PSM | Consider AV |
| CTRL-FILE-02 | Files | Malware scanning | Yes | Code search | none | Fail | SEC-LOW-001 | High | Ops | Evaluate AV |
| CTRL-SUPPLY-01 | Supply chain | Lockfiles present | Yes | Inventory | package-lock, uv.lock | Pass | — | High | Build | Maintain |
| CTRL-SUPPLY-02 | Supply chain | Dependency vulnerability management | Yes | npm audit | next advisories | Fail | SEC-HIGH-001 | High | Web | Upgrade Next |
| CTRL-SUPPLY-03 | Supply chain | CI security scanning | Yes | Repo search | no workflows | Fail | SEC-INFO-001 | High | Eng | Add CI |
| CTRL-BUILD-01 | Build/deploy | Container hardening | Yes | compose/Dockerfiles | non-root, read-only, cap_drop | Pass | — | High | Deploy | Maintain |
| CTRL-BUILD-02 | Build/deploy | Localhost publish only | Yes | compose.yml | 127.0.0.1 binds | Pass with observation | — | High | Deploy | Ensure prod proxy model |
| CTRL-BUILD-03 | Build/deploy | Branch protection | Yes | Repo only | not visible | Unable to verify | SEC-INFO-001 | Low | Git host | Confirm settings |
| CTRL-CONFIG-01 | Config | Safe production validators | Yes | Tests | config tests / SEC-TEST-001/002 | Pass | — | High | API | Maintain |
| CTRL-PRIVACY-01 | Privacy | Minimize secrets in client | Yes | Code | api-client same-origin | Pass | — | High | Web | Maintain |
| CTRL-AVAIL-01 | Availability | Health/readiness | Yes | Code | `health.py` | Pass | — | High | API | Maintain |
| CTRL-AVAIL-02 | Availability | Backup/restore | Yes | Deploy docs | documented process | Pass with observation | — | Medium | Ops | Evidence backups |
| CTRL-LEGACY-01 | Legacy | Access DB via connector only | Partial | Architecture | connector boundary | Pass with observation | — | Medium | Connector | Host hardening |
| CTRL-MOBILE-01 | Mobile | Mobile app controls | No | Inventory | no mobile app | Not applicable | — | High | — | N/A — no mobile package |
| CTRL-DESKTOP-UI-01 | Desktop UI | Electron/Tauri | No | Inventory | none | Not applicable | — | High | — | N/A — web + Windows agent only |

## Totals

| Result | Count |
| --- | --- |
| Pass | 28 |
| Pass with observation | 10 |
| Partial | 3 |
| Fail | 7 |
| Not applicable | 2 |
| Not tested | 0 |
| Unable to verify | 6 |
