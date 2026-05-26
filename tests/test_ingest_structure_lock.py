"""Structure moves blocked while ingest runs."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.ingest.running_registry import (
    assert_structure_change_allowed_for_project,
    mark_ingest_finished,
    mark_ingest_started,
)
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.operations import add_node, move_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION, NODE_TEAM


@pytest.fixture
def structure_lock_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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
    _, _, root = create_organization(display_name="Org", org_id="org-a")
    save_manifest(new_project_manifest("lib-a", display_name="A", org_id="org-a"))
    team = add_node(node_type=NODE_TEAM, display_name="Team", parent_id=root.id)[1]
    coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Coll",
        parent_id=team.id,
        project_id="lib-a",
    )[1]
    yield coll.id, team.id


def test_move_blocked_during_ingest(structure_lock_env) -> None:
    coll_id, team_id = structure_lock_env
    mark_ingest_started("lib-a")
    with pytest.raises(ValueError, match="Ingest is running"):
        move_node(coll_id, parent_id=team_id)
    mark_ingest_finished("lib-a")
    move_node(coll_id, parent_id=team_id)


def test_assert_structure_change_allowed_for_project() -> None:
    mark_ingest_started("demo")
    with pytest.raises(ValueError):
        assert_structure_change_allowed_for_project("demo")
    mark_ingest_finished("demo")
