"""API contract tests for structure node detach (floating / collections)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.loader import load_workspace, workspace_path
from local_rag.workspace.operations import add_node
from local_rag.workspace.schema import NODE_COLLECTION
from local_rag.workspace.structure_floating import is_structure_floating


@pytest.fixture
def isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    if workspace_path().is_file():
        workspace_path().unlink()
    save_manifest(new_project_manifest("alpha-kb", display_name="Alpha"))
    yield projects


def test_detach_collection_via_api(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Policies",
        parent_id=root.id,
    )[1]
    assert coll.project_id
    client = TestClient(app)
    response = client.post(f"/api/workspace/structure/nodes/{coll.id}/detach")
    assert response.status_code == 200, response.text
    body = response.json()
    node = body["node"]
    assert node["parent_id"] is None
    assert node["default_tags"].get("_structure_floating") == "true"
    reloaded = load_workspace().node_by_id(coll.id)
    assert reloaded is not None
    assert is_structure_floating(reloaded)
