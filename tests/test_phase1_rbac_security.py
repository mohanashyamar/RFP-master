"""Phase 1 RBAC security fixes — cross-org auth, route guards, scoped search ACL."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.api_key import ApiKeyMiddleware
from api.routes import config as config_routes
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.access import filter_projects_with_read_access
from local_rag.workspace.operations import add_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION, StructureNode
from local_rag.workspace.scoped_search import execute_scoped_search


@pytest.fixture
def scoped_key_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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
        json.dumps({"key-a": ["org-a"], "admin-key": ["*"]}),
    )
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-a", display_name="A"))
    save_manifest(new_project_manifest("lib-b", display_name="B"))
    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    _, _, root_b = create_organization(display_name="Org B", org_id="org-b")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Coll A",
        parent_id=root_a.id,
        project_id="lib-a",
    )
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Coll B",
        parent_id=root_b.id,
        project_id="lib-b",
    )
    from api.main import app

    yield TestClient(app)


def test_scoped_key_cannot_mutate_foreign_org_project(scoped_key_client: TestClient) -> None:
    response = scoped_key_client.post(
        "/api/projects/lib-b/ingest/dry-run",
        json={"clean_first": False},
        headers={"X-API-Key": "key-a", "X-Org-Id": "org-b"},
    )
    assert response.status_code == 403


def test_config_put_requires_platform_admin(scoped_key_client: TestClient) -> None:
    response = scoped_key_client.put(
        "/api/config",
        json={"updates": {"RETRIEVAL_TOP_K": "5"}},
        headers={"X-API-Key": "key-a"},
    )
    assert response.status_code == 403


def test_config_put_allowed_for_admin_key(scoped_key_client: TestClient) -> None:
    response = scoped_key_client.put(
        "/api/config",
        json={"updates": {}},
        headers={"X-API-Key": "admin-key"},
    )
    assert response.status_code == 200


def test_filter_projects_with_read_access_excludes_restricted() -> None:
    open_node = StructureNode(id="n-open", type="collection", display_name="Open")
    restricted_node = StructureNode(
        id="n-restricted",
        type="collection",
        display_name="Restricted",
        permissions={"read": ["alice"]},
    )
    with (
        patch("local_rag.workspace.access.load_workspace") as mock_ws,
        patch("local_rag.workspace.access.structure_node_for_project") as mock_map,
    ):
        mock_ws.return_value.node_by_id.side_effect = lambda node_id: {
            "node-open": open_node,
            "node-restricted": restricted_node,
        }[node_id]
        mock_map.side_effect = lambda project_id, _ws: (
            ("org-a", "node-open") if project_id == "lib-open" else ("org-a", "node-restricted")
        )
        filtered = filter_projects_with_read_access(["lib-open", "lib-restricted"])
    assert filtered == ["lib-open"]


def test_scoped_search_skips_restricted_collections(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-restricted"))
    _, _, root = create_organization(display_name="Org A", org_id="org-a")
    _manifest, node = add_node(
        node_type=NODE_COLLECTION,
        display_name="Restricted",
        parent_id=root.id,
        project_id="lib-restricted",
    )
    from local_rag.workspace.loader import load_workspace, save_workspace

    manifest = load_workspace()
    restricted = manifest.node_by_id(node.id)
    assert restricted is not None
    restricted.permissions = {"read": ["alice"]}
    save_workspace(manifest)
    outcome = execute_scoped_search(
        ["lib-restricted"],
        query="policy",
        max_results=3,
    )
    assert outcome.status == "empty_scope"
    assert "authorized" in outcome.message.lower()


def test_dev_mutation_blocked_without_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.runtime.security_flags import reset_runtime_security_flags_for_tests

    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.setenv("CONFIG_PROFILE", "dev")
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    monkeypatch.delenv("SMARTD_API_KEYS", raising=False)
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)

    app = FastAPI()
    app.add_middleware(ApiKeyMiddleware)
    app.include_router(config_routes.router)
    client = TestClient(app)
    response = client.put("/api/config", json={"updates": {}})
    assert response.status_code == 401
    reset_runtime_security_flags_for_tests()
