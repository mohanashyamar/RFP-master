"""Org-scoped audit event query API."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.workspace.org import create_organization


@pytest.fixture
def audit_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    monkeypatch.delenv("PROJECT_STORE", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"key-a": ["org-a"], "key-b": ["org-b"], "admin-key": ["*"]}),
    )
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    create_organization(display_name="A", org_id="org-a")
    create_organization(display_name="B", org_id="org-b")
    yield TestClient(app)


def test_org_member_key_cannot_query_audit_events(audit_client: TestClient) -> None:
    response = audit_client.get(
        "/api/organizations/org-a/audit-events",
        headers={"X-API-Key": "key-a"},
    )
    assert response.status_code == 403


def test_org_admin_can_query_own_audit_events(
    audit_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.security.jwt_auth import create_access_token
    from local_rag.security.user_scope_cache import UserScopeSnapshot

    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    token, _jti = create_access_token("admin-1", token_version=1, is_platform_admin=False)
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "org_admin"},
        token_version=1,
    )
    sample = [
        {
            "id": 1,
            "event_time": "2026-01-01T00:00:00",
            "org_id": "org-a",
            "action": "retrieval_event",
            "metadata": {},
        }
    ]
    with (
        patch("api.routes.org_audit_events._require_postgres", autospec=True),
        patch("api.routes.org_audit_events.query_data_audit_log", return_value=sample, autospec=True),
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.deps.org_role.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=None, autospec=True),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None, autospec=True),
    ):
        response = audit_client.get(
            "/api/organizations/org-a/audit-events",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["org_id"] == "org-a"
    assert body["count"] == 1


def test_org_member_jwt_cannot_query_audit_events(
    audit_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.security.jwt_auth import create_access_token
    from local_rag.security.user_scope_cache import UserScopeSnapshot

    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    token, _jti = create_access_token("member-1", token_version=1, is_platform_admin=False)
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "member"},
        token_version=1,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.deps.org_role.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=None, autospec=True),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None, autospec=True),
    ):
        response = audit_client.get(
            "/api/organizations/org-a/audit-events",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 403


def test_cross_org_audit_query_denied(audit_client: TestClient) -> None:
    response = audit_client.get(
        "/api/organizations/org-b/audit-events",
        headers={"X-API-Key": "key-a"},
    )
    assert response.status_code == 403
