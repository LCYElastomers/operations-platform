"""Security assessment regression tests (SEC-TEST-*).

These tests document and lock security properties reviewed during the
2026-11-11 repository security assessment. They do not require a database.
They must not change production behavior.
"""

from __future__ import annotations

import pytest
from fastapi import Response
from fastapi.testclient import TestClient

from app.auth import credentials, sessions
from app.core.config import ConnectorCredentials, Settings
from app.core.machine_auth import generate_secret, secret_digest, verify_connector
from app.main import create_app
from app.reports.excel import _cell_value


# SEC-TEST-001 — production refuses insecure session cookies
def test_sec_001_production_refuses_insecure_session_cookie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Security objective: fail closed when SESSION_COOKIE_SECURE=false in production.
    Threat: session cookie theft on cleartext HTTP in production.
    """
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("MOISTURE_DATA_SOURCE", "database")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:placeholder-pw@db/x")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
    with pytest.raises(ValueError, match="SESSION_COOKIE_SECURE"):
        Settings(_env_file=None)


# SEC-TEST-002 — production refuses unauthenticated ingestion
def test_sec_002_production_refuses_unauthenticated_ingestion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Security objective: fail closed for development-unauthenticated ingestion.
    Threat: anonymous machine writes to production data.
    """
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("MOISTURE_DATA_SOURCE", "database")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:placeholder-pw@db/x")
    monkeypatch.setenv("INGESTION_AUTH_MODE", "development-unauthenticated")
    with pytest.raises(ValueError, match="development-unauthenticated"):
        Settings(_env_file=None)


# SEC-TEST-003 — Argon2id password hashing
def test_sec_003_passwords_use_argon2id() -> None:
    """Security objective: passwords are stored with Argon2id, not reversible or weak hashes.
    Threat: credential disclosure from database backup.
    """
    password = "tide pool lantern 7"  # noqa: S105 - test value
    hashed = credentials.hash_password(password)
    assert hashed.startswith("$argon2id$")
    assert password not in hashed
    assert credentials.verify_password(hashed, password)
    assert not credentials.verify_password(hashed, "wrong password!!")


# SEC-TEST-004 — session cookie flags
def test_sec_004_session_cookie_flags_are_restrictive() -> None:
    """Security objective: session cookie is HttpOnly, Secure, SameSite=Lax, host-only.
    Threat: XSS cookie theft, cross-site cookie send, subdomain cookie injection.
    """
    settings = Settings(_env_file=None)
    response = Response()
    sessions.set_session_cookie(response, "assessment-token", settings)
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-op_session=")
    lowered = cookie.lower()
    assert "httponly" in lowered
    assert "secure" in lowered
    assert "samesite=lax" in lowered
    assert "domain=" not in lowered


# SEC-TEST-005 — CSRF header required for sign-in
def test_sec_005_sign_in_requires_csrf_header() -> None:
    """Security objective: cross-site form posts cannot create a session.
    Threat: login CSRF / session fixation via cross-site POST.
    """
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/auth/sign-in",
            json={"email": "auditor@example.test", "password": "x" * 12},
        )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "csrf_check_failed"


# SEC-TEST-006 — protected API rejects anonymous callers
def test_sec_006_protected_api_rejects_anonymous() -> None:
    """Security objective: missing authentication yields 401, not data.
    Threat: unauthenticated access to quality cost records.
    """
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/quality/cost/records")
    assert response.status_code == 401
    assert response.json()["detail"]["error"] == "authentication_required"


# SEC-TEST-007 — connector digests never authenticate as secrets
def test_sec_007_connector_digest_is_not_a_secret() -> None:
    """Security objective: config digests cannot authenticate as secrets.

    Threat: configuration disclosure used as a bearer token.
    """
    secret = generate_secret()
    digest = secret_digest(secret)
    connectors = {
        "assessment-connector": ConnectorCredentials(
            secret_sha256=[digest],
            source_systems=["access-qryFINISHING-AVG"],
        )
    }
    assert verify_connector(connectors, "assessment-connector", secret) is not None
    assert verify_connector(connectors, "assessment-connector", digest) is None


# SEC-TEST-008 — Excel text cells currently pass through formula-like strings
def test_sec_008_excel_text_cells_currently_pass_formula_prefix() -> None:
    """Security objective: document current export behavior for formula injection review.
    Threat: CSV/Excel formula injection when exported text begins with =, +, -, or @.
    Note: this test locks observed behavior; remediation should change the expected
    result to a neutralized value (for example a leading apostrophe) and update this test.
    """
    assert _cell_value("=cmd|'/c calc'!A0", "text") == "=cmd|'/c calc'!A0"
    assert _cell_value(42, "int") == 42
