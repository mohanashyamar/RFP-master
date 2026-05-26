"""Project CRUD routes reject cross-organization access."""

from __future__ import annotations

from pathlib import Path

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
def guard_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-a"))
    save_manifest(new_project_manifest("lib-b"))
    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    create_organization(display_name="Org B", org_id="org-b")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="A",
        parent_id=root_a.id,
        project_id="lib-a",
    )
    set_active_org_id("org-a")
    yield TestClient(app)


def test_get_foreign_project_returns_403(guard_env: TestClient) -> None:
    r = guard_env.get("/api/projects/lib-b")
    assert r.status_code == 403
