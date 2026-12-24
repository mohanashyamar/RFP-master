"""Reparent: retag metadata, corpus.tags sync, and scope resolution."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.org.metadata_retag import build_retagged_metadatas
from local_rag.project.loader import load_manifest, save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.loader import load_workspace, save_workspace, workspace_path
from local_rag.workspace.operations import (
    add_node,
    collection_project_ids_for_scope,
    delete_node,
    move_node,
)
from local_rag.workspace.operations_helpers import sync_project_corpus_tags_from_structure
from local_rag.workspace.schema import NODE_COLLECTION, NODE_DIVISION, NODE_TEAM
from tests.http_auth import install_api_keys, org_admin_request, org_headers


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


def test_build_retagged_metadatas_strips_old_corpus_tags() -> None:
    old_meta = {
        "project_id": "proposals",
        "team": "OldTeam",
        "business_unit": "LegacyBU",
        "source": "doc.pdf",
    }
    new_metas = build_retagged_metadatas(
        metas=[old_meta],
        project_id="proposals",
        org_id="default",
        node_id="node-coll",
        tags={"team": "NewTeam"},
    )
    row = new_metas[0]
    assert row["team"] == "NewTeam"
    assert "business_unit" not in row
    assert row["source"] == "doc.pdf"
    assert row["structure_node_id"] == "node-coll"


def test_move_collection_updates_scope_and_corpus_tags(isolated_workspace: Path) -> None:
    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="Eng", parent_id=root.id)[1]
    team_a = add_node(node_type=NODE_TEAM, display_name="TeamA", parent_id=div.id)[1]
    team_b = add_node(node_type=NODE_TEAM, display_name="TeamB", parent_id=div.id)[1]
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Policies",
        parent_id=root.id,
    )[1]
    assert coll.project_id
    ws = load_workspace()
    for node_id, team_tag in ((team_a.id, "TeamA"), (team_b.id, "TeamB")):
        node = ws.node_by_id(node_id)
        if node:
            node.default_tags = {"team": team_tag}
    save_workspace(ws)

    with patch("local_rag.org.metadata_ops.retag_project_ids", return_value={"chunks_updated": 1}):
        move_node(coll.id, parent_id=team_b.id)

    ws_after = load_workspace()
    moved = ws_after.node_by_id(coll.id)
    assert moved is not None
    assert moved.parent_id == team_b.id
    assert moved.default_tags.get("team") == "TeamB"

    assert coll.project_id in collection_project_ids_for_scope(team_b.id)
    assert coll.project_id not in collection_project_ids_for_scope(team_a.id)
    assert coll.project_id in collection_project_ids_for_scope(root.id)

    sync_project_corpus_tags_from_structure(coll.project_id)
    proj = load_manifest(coll.project_id)
    assert proj is not None
    assert proj.corpus.get("tags", {}).get("team") == "TeamB"


def test_move_collection_via_api_returns_structure(
    isolated_workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient

    from api.main import app

    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="Eng", parent_id=root.id)[1]
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Lib",
        parent_id=root.id,
    )[1]
    with patch("local_rag.org.metadata_ops.retag_project_ids", return_value={"chunks_updated": 0}):
        client = TestClient(app)
        with org_admin_request(monkeypatch, root.org_id or "default") as headers:
            response = client.post(
                f"/api/workspace/structure/nodes/{coll.id}/move",
                json={"parent_id": div.id},
                headers=headers,
            )
    assert response.status_code == 200, response.text
    node = response.json()["node"]
    assert node["parent_id"] == div.id
    assert coll.project_id in collection_project_ids_for_scope(div.id)
    assert coll.project_id in collection_project_ids_for_scope(root.id)


def test_delete_structure_node_via_api_returns_200(
    isolated_workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient

    from api.main import app

    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="RemoveMe", parent_id=root.id)[1]
    with patch("local_rag.org.metadata_ops.purge_project_chunks", return_value=0):
        client = TestClient(app)
        with org_admin_request(monkeypatch, root.org_id or "default") as headers:
            response = client.delete(
                f"/api/workspace/structure/nodes/{div.id}",
                params={"cascade": "true"},
                headers=headers,
            )
    assert response.status_code == 200, response.text
    assert load_workspace().node_by_id(div.id) is None


def test_member_api_key_cannot_move_structure_node(isolated_workspace: Path) -> None:
    from fastapi.testclient import TestClient

    from api.main import app

    ws = load_workspace()
    root = ws.root()
    assert root is not None
    div = add_node(node_type=NODE_DIVISION, display_name="Eng", parent_id=root.id)[1]
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Lib",
        parent_id=root.id,
    )[1]
    response = TestClient(app).post(
        f"/api/workspace/structure/nodes/{coll.id}/move",
        json={"parent_id": div.id},
        headers=org_headers(root.org_id),
    )
    assert response.status_code == 403
    assert load_workspace().node_by_id(coll.id).parent_id == root.id


def test_delete_missing_structure_node_returns_404(isolated_workspace: Path) -> None:
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    response = client.delete(
        "/api/workspace/structure/nodes/node-does-not-exist",
        params={"cascade": "true"},
        headers=org_headers("default"),
    )
    assert response.status_code == 404


def test_retag_after_move_marks_stale_when_chroma_fails(isolated_workspace: Path) -> None:
    from local_rag.workspace.metadata_stale import is_metadata_stale
    from local_rag.workspace.operations_helpers import retag_projects_after_structure_change

    ws = load_workspace()
    root = ws.root()
    assert root is not None
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Lib",
        parent_id=root.id,
    )[1]
    assert coll.project_id
    with patch(
        "local_rag.org.metadata_ops.retag_project_ids",
        side_effect=RuntimeError("CHROMA_HOST is required"),
    ):
        retag_projects_after_structure_change([coll.project_id])
    assert is_metadata_stale(coll.project_id)
