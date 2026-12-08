"""Document Control foundation (DOCCTRL-010): permissions, reference data and API."""

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient
from principals import as_user

from app.auth.roles import STANDARD_ROLES
from app.core.authorization import get_user_principal
from app.core.permissions import Permission
from app.documents.reference import (
    DEFAULT_DOCUMENT_TYPE,
    DEPARTMENTS,
    DOCUMENT_TYPES,
)
from app.documents.service import list_document_types
from app.main import create_app

VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION = next(VERSIONS.glob("*-0021_document_control_foundation.py"))
ROLES = {role.code: role for role in STANDARD_ROLES}
P = Permission


def _migration():
    spec = importlib.util.spec_from_file_location("migration_0021", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_department_seed_matches_reference() -> None:
    migration = _migration()
    assert migration.DEPARTMENTS == DEPARTMENTS
    codes = [code for code, _, _ in DEPARTMENTS]
    assert len(codes) == len(set(codes)) == 8
    assert codes == ["PROD", "QUAL", "MAINT", "ENV", "LAB", "SAFE", "ENG", "IT"]


def test_department_seed_is_idempotent_sql() -> None:
    source = MIGRATION.read_text(encoding="utf-8")
    assert "ON CONFLICT (code) DO NOTHING" in source
    assert "INSERT INTO {DOCUMENTS}.departments" in source
    assert "controlled_documents" not in source
    assert "document_reviews" not in source


def test_document_types_default_to_sop() -> None:
    assert DEFAULT_DOCUMENT_TYPE == "sop"
    assert list(DOCUMENT_TYPES) == [
        "sop",
        "work_instruction",
        "policy",
        "procedure",
        "form",
        "checklist",
        "manual",
        "method",
        "matrix",
        "register",
        "map",
        "evaluation",
        "reference",
        "chart",
        "rms",
        "other",
    ]
    payload = list_document_types()
    assert payload.default_code == "sop"
    assert payload.document_types[0].code == "sop"
    assert payload.document_types[0].is_default is True
    assert sum(1 for item in payload.document_types if item.is_default) == 1


def test_document_control_admin_holds_every_document_control_permission() -> None:
    granted = ROLES["DOCUMENT_CONTROL_ADMIN"].permissions
    assert {p for p in Permission if p.value.startswith("documentControl.")} <= granted
    assert P.APP_VIEW in granted
    assert not granted & {P.USERS_MANAGE, P.ROLES_MANAGE, P.QUALITY_ADMIN, P.SAFETY_ADMIN}


def test_existing_roles_do_not_gain_document_control_except_admin() -> None:
    for code, role in ROLES.items():
        if code in {"ADMIN", "DOCUMENT_CONTROL_ADMIN", "DOCUMENT_CONTROL_USER"}:
            continue
        assert not any(p.value.startswith("documentControl.") for p in role.permissions), code


def test_unauthorized_requests_are_refused() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/documents/setup").status_code == 401
        assert client.get("/api/v1/documents/departments").status_code == 401
        assert client.get("/api/v1/documents/document-types").status_code == 401


def test_viewer_without_document_control_is_forbidden() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.APP_VIEW, P.QUALITY_VIEW)
    with TestClient(app) as client:
        assert client.get("/api/v1/documents/document-types").status_code == 403
        assert client.get("/api/v1/documents/setup").status_code == 403
    app.dependency_overrides.clear()


def test_document_types_endpoint_for_authorized_user() -> None:
    app = create_app()
    app.dependency_overrides[get_user_principal] = lambda: as_user(P.DOCUMENT_CONTROL_VIEW)
    with TestClient(app) as client:
        response = client.get("/api/v1/documents/document-types")
    app.dependency_overrides.clear()
    assert response.status_code == 200
    body = response.json()
    assert body["defaultCode"] == "sop"
    assert body["documentTypes"][0] == {"code": "sop", "name": "SOP", "isDefault": True}
