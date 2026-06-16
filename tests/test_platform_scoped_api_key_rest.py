"""REST parity: platform-scoped API keys blocked on org-level routes."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.workspace.org import create_organization


@pytest.fixture
def org_api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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
        json.dumps({"key-a": ["org-a"], "admin-key": ["*"]}),
    )
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    create_organization(display_name="A", org_id="org-a")
    yield TestClient(app)


def test_platform_scoped_key_blocked_on_org_members(org_api_client: TestClient) -> None:
    with (
        patch("api.routes.organizations._require_postgres_for_org_members"),
        patch("local_rag.security.user_store.list_org_members", return_value=[]),
    ):
        response = org_api_client.get(
            "/api/organizations/org-a/members",
            headers={"X-API-Key": "admin-key"},
        )
    assert response.status_code == 403
    detail = response.json().get("detail", "")
    if isinstance(detail, dict):
        detail = str(detail.get("detail", detail))
    assert "Org-scoped API key" in detail or "Access denied" in detail


def test_org_scoped_key_allowed_on_org_audit_events(org_api_client: TestClient) -> None:
    with (
        patch("api.routes.org_audit_events._require_postgres"),
        patch("api.routes.org_audit_events.query_data_audit_log", return_value=[]),
    ):
        response = org_api_client.get(
            "/api/organizations/org-a/audit-events",
            headers={"X-API-Key": "key-a"},
        )
    assert response.status_code == 200
