"""Cross-organization API isolation tests."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.org.context import set_active_org_id
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.operations import add_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION


@pytest.fixture
def isolation_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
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
    set_active_org_id("org-a")
    yield TestClient(app)


def test_project_search_rejects_foreign_org_project(isolation_env: TestClient) -> None:
    client = isolation_env
    r = client.post("/api/projects/lib-b/search", json={"query": "test", "max_results": 3})
    assert r.status_code == 403


def test_activate_does_not_stop_other_org(isolation_env: TestClient) -> None:
    client = isolation_env
    with patch("api.routes.organizations.get_org_registry_service") as mock_reg:
        registry = mock_reg.return_value
        registry.activate_org.return_value = "org-b"
        r = client.post("/api/organizations/org-b/activate")
    assert r.status_code == 200
    registry.activate_org.assert_called_once_with("org-b", stop_previous=False)
