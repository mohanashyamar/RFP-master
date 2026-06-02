"""Placement matrix for flexible workspace hierarchy rules."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.workspace.loader import load_workspace, workspace_path
from local_rag.workspace.operations import add_node
from local_rag.workspace.schema import NODE_COLLECTION, NODE_DIVISION, NODE_TEAM
from local_rag.workspace.structure_rules import (
    build_structure_rules,
    can_place_under,
)
from local_rag.workspace.validator import validate_workspace


@pytest.fixture
def isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import new_project_manifest

    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    if workspace_path().is_file():
        workspace_path().unlink()
    save_manifest(new_project_manifest("alpha-kb", display_name="Alpha"))
    yield projects


def test_flexible_placement_matrix(isolated_workspace: Path) -> None:
    ws = load_workspace()
    assert ws.is_flexible_structure()

    assert can_place_under(ws, child_type=NODE_DIVISION, parent_type="organization")
    assert can_place_under(ws, child_type=NODE_TEAM, parent_type="organization")
    assert can_place_under(ws, child_type=NODE_TEAM, parent_type=NODE_DIVISION)
    assert can_place_under(ws, child_type=NODE_COLLECTION, parent_type="organization")
    assert can_place_under(ws, child_type=NODE_COLLECTION, parent_type=NODE_DIVISION)
    assert can_place_under(ws, child_type=NODE_COLLECTION, parent_type=NODE_TEAM)

    assert not can_place_under(ws, child_type=NODE_DIVISION, parent_type=NODE_DIVISION)
    assert not can_place_under(ws, child_type=NODE_DIVISION, parent_type=NODE_TEAM)
    assert not can_place_under(ws, child_type=NODE_TEAM, parent_type=NODE_TEAM)
    assert not can_place_under(ws, child_type=NODE_TEAM, parent_type=NODE_COLLECTION)
    assert not can_place_under(ws, child_type=NODE_COLLECTION, parent_type=NODE_COLLECTION)
    assert not can_place_under(ws, child_type=NODE_DIVISION, parent_type=NODE_COLLECTION)


def test_structure_rules_api_shape(isolated_workspace: Path) -> None:
    ws = load_workspace()
    rules = build_structure_rules(ws)
    assert rules["allowed_parent_types"][NODE_DIVISION] == ["organization"]
    assert set(rules["allowed_parent_types"][NODE_TEAM]) == {"organization", "division"}
    assert set(rules["allowed_parent_types"][NODE_COLLECTION]) == {
        "organization",
        "division",
        "team",
    }
    assert rules["allowed_child_types"][NODE_COLLECTION] == []
    assert "collection" not in rules["allowed_parent_types"][NODE_COLLECTION]


def test_add_invalid_parent_rejected(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    team = add_node(node_type=NODE_TEAM, display_name="T", parent_id=root.id)[1]
    with pytest.raises(ValueError, match="Cannot place"):
        add_node(node_type=NODE_DIVISION, display_name="Bad", parent_id=team.id)


def test_existing_invalid_placement_surfaces_validation(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    team = add_node(node_type=NODE_TEAM, display_name="T", parent_id=root.id)[1]
    div = ws.node_by_id(
        add_node(node_type=NODE_DIVISION, display_name="D", parent_id=root.id)[1].id,
    )
    assert div is not None
    div.parent_id = team.id
    issues = validate_workspace(ws)
    assert any(i.code == "WORKSPACE_INVALID_PARENT" and i.severity == "block" for i in issues)
