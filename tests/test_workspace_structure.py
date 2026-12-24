"""Workspace structure tree operations."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.project.loader import load_manifest, save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.loader import load_workspace, workspace_path
from local_rag.workspace.migrate import adopt_legacy_projects
from local_rag.workspace.operations import add_node, delete_node, detach_node, move_node, update_node
from local_rag.workspace.structure_floating import is_structure_floating
from local_rag.workspace.project_factory import project_dir
from local_rag.workspace.schema import NODE_COLLECTION, NODE_DIVISION, NODE_TEAM, allowed_child_types
from local_rag.workspace.validator import validate_workspace


@pytest.fixture
def isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    if workspace_path().is_file():
        workspace_path().unlink()
    manifest = new_project_manifest("alpha-kb", display_name="Alpha")
    save_manifest(manifest)
    yield projects


def test_adopt_legacy_builds_tree(isolated_workspace: Path) -> None:
    ws = adopt_legacy_projects("Test Org")
    issues = validate_workspace(ws)
    assert not any(i.severity == "block" for i in issues)
    collections = [n for n in ws.nodes if n.type == NODE_COLLECTION]
    assert len(collections) == 1
    assert collections[0].project_id == "alpha-kb"


def test_collection_under_organization(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Direct",
        parent_id=root.id,
    )[1]
    assert coll.parent_id == root.id
    assert coll.project_id


def test_collection_under_division(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="Legal", parent_id=root.id)[1]
    coll = add_node(node_type=NODE_COLLECTION, display_name="Contracts", parent_id=div.id)[1]
    assert coll.parent_id == div.id


def test_nested_collection_under_collection_rejected(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    parent_coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Parent Lib",
        parent_id=root.id,
    )[1]
    with pytest.raises(ValueError, match="Cannot place"):
        add_node(
            node_type=NODE_COLLECTION,
            display_name="Sub 2025",
            parent_id=parent_coll.id,
        )


def test_reject_organization_as_non_root_child(isolated_workspace: Path) -> None:
    from local_rag.workspace.schema import NODE_ORGANIZATION

    ws = load_workspace()
    root = ws.root()
    assert root is not None
    with pytest.raises(ValueError, match="organization"):
        add_node(
            node_type=NODE_ORGANIZATION,
            display_name="Duplicate Org",
            parent_id=root.id,
        )


def test_move_division_under_team_rejected(isolated_workspace: Path) -> None:
    from local_rag.workspace.validator import validate_move

    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="D", parent_id=root.id)[1]
    team = add_node(node_type=NODE_TEAM, display_name="T", parent_id=div.id)[1]
    issues = validate_move(load_workspace(), div.id, new_parent_id=team.id)
    assert any(i.code == "WORKSPACE_INVALID_MOVE" for i in issues)


def test_structure_rules_no_nested_collections(isolated_workspace: Path) -> None:
    from local_rag.workspace.structure_rules import build_structure_rules

    ws = load_workspace()
    rules = build_structure_rules(ws)
    coll_parents = rules["allowed_parent_types"].get(NODE_COLLECTION, [])
    assert "collection" not in coll_parents
    assert rules["allowed_child_types"].get(NODE_COLLECTION, []) == []


def test_static_child_types_allow_sub_collection() -> None:
    """Fixed (non-flexible) schema still allows nested collections under collection."""
    assert NODE_COLLECTION in allowed_child_types(NODE_COLLECTION)


def test_add_team_and_collection(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div_pair = add_node(
        node_type=NODE_DIVISION,
        display_name="Sales",
        parent_id=root.id,
    )
    div = div_pair[1]
    _team_pair = add_node(
        node_type=NODE_TEAM,
        display_name="North",
        parent_id=div.id,
    )
    team = _team_pair[1]
    _coll_pair = add_node(
        node_type=NODE_COLLECTION,
        display_name="Policies",
        parent_id=team.id,
    )
    coll = _coll_pair[1]
    assert coll.project_id
    assert load_manifest(coll.project_id) is not None


def test_move_team_updates_parent(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div_a = add_node(node_type=NODE_DIVISION, display_name="A", parent_id=root.id)[1]
    div_b = add_node(node_type=NODE_DIVISION, display_name="B", parent_id=root.id)[1]
    team = add_node(node_type=NODE_TEAM, display_name="T1", parent_id=div_a.id)[1]
    moved = move_node(team.id, parent_id=div_b.id)
    assert moved.parent_id == div_b.id


def test_detach_team_removes_parent_without_org_link(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="Eng", parent_id=root.id)[1]
    team = add_node(node_type=NODE_TEAM, display_name="T1", parent_id=div.id)[1]
    detached = detach_node(team.id)
    assert detached.parent_id is None
    assert is_structure_floating(detached)
    assert detached.parent_id != root.id
    blocking = [i for i in validate_workspace(load_workspace()) if i.severity == "block"]
    assert any(i.code == "WORKSPACE_UNPLACED_NODE" for i in blocking)
    assert not [i for i in blocking if i.code != "WORKSPACE_UNPLACED_NODE"]


def test_move_from_floating_clears_floating_and_sets_parent(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div_a = add_node(node_type=NODE_DIVISION, display_name="A", parent_id=root.id)[1]
    div_b = add_node(node_type=NODE_DIVISION, display_name="B", parent_id=root.id)[1]
    team = add_node(node_type=NODE_TEAM, display_name="T1", parent_id=div_a.id)[1]
    detach_node(team.id)
    moved = move_node(team.id, parent_id=div_b.id)
    assert moved.parent_id == div_b.id
    assert not is_structure_floating(moved)


def test_detach_collection_preserves_floating_and_validates(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Policies",
        parent_id=root.id,
    )[1]
    assert coll.project_id
    detached = detach_node(coll.id)
    assert detached.parent_id is None
    assert is_structure_floating(detached)
    reloaded = load_workspace().node_by_id(coll.id)
    assert reloaded is not None
    assert is_structure_floating(reloaded)
    blocking = [i for i in validate_workspace(load_workspace()) if i.severity == "block"]
    assert any(i.code == "WORKSPACE_UNPLACED_NODE" for i in blocking)


def test_detach_already_unlinked_is_idempotent(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="Eng", parent_id=root.id)[1]
    team = add_node(node_type=NODE_TEAM, display_name="T1", parent_id=div.id)[1]
    detach_node(team.id)
    again = detach_node(team.id)
    assert again.parent_id is None
    assert is_structure_floating(again)
    blocking = [i for i in validate_workspace(load_workspace()) if i.severity == "block"]
    assert any(i.code == "WORKSPACE_UNPLACED_NODE" for i in blocking)


def test_move_without_parent_rejected(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="Eng", parent_id=root.id)[1]
    team = add_node(node_type=NODE_TEAM, display_name="T1", parent_id=div.id)[1]
    with pytest.raises(ValueError, match="Remove the hierarchy link"):
        move_node(team.id, parent_id=None)


def test_collection_scope_resolves_descendants(isolated_workspace: Path) -> None:
    from local_rag.workspace.operations import collection_project_ids_for_scope

    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="Eng", parent_id=root.id)[1]
    team = add_node(node_type=NODE_TEAM, display_name="Backend", parent_id=div.id)[1]
    coll = add_node(node_type=NODE_COLLECTION, display_name="Runbooks", parent_id=team.id)[1]
    assert coll.project_id
    scoped = collection_project_ids_for_scope(div.id)
    assert coll.project_id in scoped


def test_delete_collection_hard(isolated_workspace: Path) -> None:
    ws = load_workspace()
    teams = [n for n in ws.nodes if n.type == NODE_TEAM]
    assert teams
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Temp",
        parent_id=teams[0].id,
    )[1]
    pid = coll.project_id
    assert pid
    from unittest.mock import patch

    with patch("local_rag.org.metadata_ops.purge_project_chunks", return_value=0):
        delete_node(coll.id, cascade=True, hard_project=True)
    assert load_manifest(pid) is None


def test_add_node_rejects_invalid_parent_type_early(isolated_workspace: Path) -> None:
    from local_rag.workspace.schema import NODE_ORGANIZATION

    ws = load_workspace()
    root = ws.root()
    assert root is not None
    team = add_node(node_type=NODE_TEAM, display_name="T", parent_id=root.id)[1]
    with pytest.raises(ValueError, match="Cannot place"):
        add_node(
            node_type=NODE_ORGANIZATION,
            display_name="Nested Org",
            parent_id=team.id,
        )


def test_build_structure_response_scoped_by_org_id(isolated_workspace: Path) -> None:
    from local_rag.workspace.operations import build_structure_response
    from local_rag.workspace.org import create_organization

    create_organization(display_name="Other", org_id="org-other")
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    org_id = root.org_id or "default"
    scoped = build_structure_response(ws, org_id=org_id)
    assert all(n.get("org_id") in (org_id, None) for n in scoped["nodes"])
    assert len(scoped["nodes"]) <= len(ws.nodes)


def test_update_node_persists_permissions(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Restricted",
        parent_id=root.id,
    )[1]
    updated = update_node(coll.id, permissions={"read": ["alice", "bob"]})
    assert updated.permissions == {"read": ["alice", "bob"]}
    reloaded = load_workspace().node_by_id(coll.id)
    assert reloaded is not None
    assert reloaded.permissions == {"read": ["alice", "bob"]}
    cleared = update_node(coll.id, permissions={})
    assert cleared.permissions == {}


def test_delete_collection_archives_when_cascade_soft(isolated_workspace: Path) -> None:
    ws = load_workspace()
    teams = [n for n in ws.nodes if n.type == NODE_TEAM]
    assert teams
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="ArchiveMe",
        parent_id=teams[0].id,
    )[1]
    pid = coll.project_id
    assert pid
    live_dir = project_dir(pid)
    assert live_dir.is_dir()
    from unittest.mock import patch

    with patch("local_rag.org.metadata_ops.purge_project_chunks", return_value=0):
        delete_node(coll.id, cascade=True, hard_project=False)
    assert not live_dir.is_dir()
    assert (live_dir.parent / f"{pid}.archived").is_dir()
    assert load_manifest(pid) is None
