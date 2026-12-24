"""Unplaced structure nodes: validation, API fields, and completeness gates."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.loader import load_workspace, workspace_path
from local_rag.workspace.operations import add_node, detach_node, move_node
from local_rag.workspace.schema import NODE_DIVISION, NODE_TEAM
from local_rag.workspace.structure_completeness import assert_org_structure_complete
from local_rag.workspace.structure_floating import is_structure_floating, list_unplaced_nodes
from local_rag.workspace.validator import validate_workspace, _validate_unplaced_nodes
from tests.http_auth import install_api_keys, org_headers


@pytest.fixture
def isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    install_api_keys(monkeypatch, "default")
    if workspace_path().is_file():
        workspace_path().unlink()
    save_manifest(new_project_manifest("alpha-kb", display_name="Alpha"))
    yield projects


def test_floating_team_emits_unplaced_issue(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    team = add_node(node_type=NODE_TEAM, display_name="Floating", parent_id=root.id)[1]
    detached = detach_node(team.id)
    assert is_structure_floating(detached)
    issues = _validate_unplaced_nodes(ws, org_id=root.org_id)
    assert any(i.code == "WORKSPACE_UNPLACED_NODE" for i in issues)
    assert team.id in [n.id for n in list_unplaced_nodes(ws, org_id=root.org_id)]


def test_move_from_floating_clears_unplaced(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="Eng", parent_id=root.id)[1]
    team = add_node(node_type=NODE_TEAM, display_name="Squad", parent_id=root.id)[1]
    detach_node(team.id)
    assert list_unplaced_nodes(load_workspace(), org_id=root.org_id)
    moved = move_node(team.id, parent_id=div.id)
    assert not is_structure_floating(moved)
    reloaded = load_workspace()
    assert not list_unplaced_nodes(reloaded, org_id=root.org_id)
    issues = validate_workspace(reloaded)
    assert not any(i.code == "WORKSPACE_UNPLACED_NODE" for i in issues)


def test_get_structure_reports_incomplete(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    team = add_node(node_type=NODE_TEAM, display_name="Float", parent_id=root.id)[1]
    detach_node(team.id)
    client = TestClient(app)
    response = client.get(
        "/api/workspace/structure",
        headers=org_headers(root.org_id),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["structure_complete"] is False
    assert body["unplaced_count"] >= 1
    assert team.id in body["unplaced_node_ids"]
    assert any(i["code"] == "WORKSPACE_UNPLACED_NODE" for i in body["issues"])


def test_assert_org_structure_complete_raises(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    team = add_node(node_type=NODE_TEAM, display_name="Float", parent_id=root.id)[1]
    detach_node(team.id)
    with pytest.raises(ValueError, match="must be placed"):
        assert_org_structure_complete(root.org_id)


def test_org_search_blocked_when_unplaced(isolated_workspace: Path) -> None:
    from unittest.mock import patch

    ws = load_workspace()
    root = ws.root()
    assert root is not None
    team = add_node(node_type=NODE_TEAM, display_name="Float", parent_id=root.id)[1]
    detach_node(team.id)
    client = TestClient(app)
    with patch("api.services.org_query.run_org_search") as mock_search:
        response = client.post(
            f"/api/organizations/{root.org_id}/search",
            json={"query": "policy", "max_results": 3},
            headers=org_headers(root.org_id),
        )
    assert response.status_code == 400, response.text
    assert "must be placed" in response.json()["detail"]
    mock_search.assert_not_called()
    assert team.id in [n.id for n in list_unplaced_nodes(load_workspace(), org_id=root.org_id)]
