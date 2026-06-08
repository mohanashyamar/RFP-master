"""HTTP org routes enforce org-scoped API keys."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.security.api_key_registry import bind_request_api_key_scope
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
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"key-a": ["org-a"], "key-b": ["org-b"], "admin-key": ["*"]}),
    )
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    create_organization(display_name="A", org_id="org-a")
    create_organization(display_name="B", org_id="org-b")
    yield TestClient(app)


def test_scoped_key_can_search_own_org(org_api_client: TestClient) -> None:
    with patch("api.services.org_query.run_org_search") as mock_search:
        mock_search.return_value = {
            "status": "empty_scope",
            "message": "No collections",
            "results": [],
            "org_id": "org-a",
            "scope_node_id": "x",
            "project_ids": [],
        }
        r = org_api_client.post(
            "/api/organizations/org-a/search",
            json={"query": "policy", "max_results": 3},
            headers={"X-API-Key": "key-a"},
        )
    assert r.status_code == 200


def test_scoped_key_rejects_other_org(org_api_client: TestClient) -> None:
    r = org_api_client.post(
        "/api/organizations/org-b/search",
        json={"query": "policy", "max_results": 3},
        headers={"X-API-Key": "key-a"},
    )
    assert r.status_code == 403


def test_scoped_key_cannot_create_organization(org_api_client: TestClient) -> None:
    r = org_api_client.post(
        "/api/organizations",
        json={"display_name": "New Org", "storage_profile": "local"},
        headers={"X-API-Key": "key-a"},
    )
    assert r.status_code == 403


def test_admin_key_can_create_organization(org_api_client: TestClient) -> None:
    with patch("local_rag.vectorstore.chroma_client.provision_org_chroma"):
        r = org_api_client.post(
            "/api/organizations",
            json={"display_name": "Gamma", "storage_profile": "local", "org_id": "org-g"},
            headers={"X-API-Key": "admin-key"},
        )
    assert r.status_code == 200
    assert r.json()["organization"]["id"] == "org-g"


def test_invalid_key_returns_401(org_api_client: TestClient) -> None:
    r = org_api_client.post(
        "/api/organizations/org-a/search",
        json={"query": "policy", "max_results": 3},
        headers={"X-API-Key": "not-a-real-key"},
    )
    assert r.status_code == 401


def test_scoped_key_cannot_access_workspace_other_org(org_api_client: TestClient) -> None:
    r = org_api_client.get(
        "/api/workspace/explorer",
        params={"scope_node_id": "root", "org_id": "org-b"},
        headers={"X-API-Key": "key-a"},
    )
    assert r.status_code == 403


def test_scoped_key_cannot_start_other_org(org_api_client: TestClient) -> None:
    r = org_api_client.post(
        "/api/organizations/org-b/start",
        headers={"X-API-Key": "key-a"},
    )
    assert r.status_code == 403


def test_scoped_key_cannot_list_other_org_projects(org_api_client: TestClient) -> None:
    r = org_api_client.get(
        "/api/projects",
        params={"org_id": "org-b"},
        headers={"X-API-Key": "key-a"},
    )
    assert r.status_code == 403


def test_scoped_key_lists_only_allowed_organizations(org_api_client: TestClient) -> None:
    from local_rag.org_registry import OrgRuntimeStatus

    status = OrgRuntimeStatus(
        org_id="org-a",
        running=True,
        warmed_count=0,
        total_collections=0,
        project_ids_running=[],
        cache_warning=False,
        warm_mode="stopped",
    )
    with patch("api.routes.organizations.get_org_registry_service") as mock_registry:
        registry = mock_registry.return_value
        registry.running_org_ids_for_scope.return_value = ["org-a"]
        registry.active_org_id.return_value = "org-a"
        registry.org_runtime_status.return_value = status
        registry.is_org_stopped.return_value = False
        registry.get_runtime_error.return_value = None
        r = org_api_client.get(
            "/api/organizations",
            headers={"X-API-Key": "key-a"},
        )
    assert r.status_code == 200
    body = r.json()
    org_ids = {item["id"] for item in body["organizations"]}
    assert org_ids == {"org-a"}
    assert body["running_org_ids"] == ["org-a"]
