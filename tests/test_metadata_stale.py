"""Metadata stale tracking after structure tag changes."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.workspace.loader import clear_workspace_cache
from local_rag.workspace.metadata_stale import is_metadata_stale, mark_metadata_stale
from local_rag.workspace.operations import update_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION, NODE_TEAM


@pytest.fixture
def stale_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    clear_workspace_cache()
    from local_rag.workspace.operations import add_node

    _, _, root = create_organization(display_name="Org", org_id="org-a")
    _, team = add_node(
        node_type=NODE_TEAM,
        display_name="Team",
        parent_id=root.id,
    )
    _, coll = add_node(
        node_type=NODE_COLLECTION,
        display_name="Lib",
        parent_id=team.id,
        project_id="lib-1",
    )
    yield coll


def test_tag_edit_marks_collection_stale(stale_env) -> None:
    team_id = stale_env.parent_id
    assert team_id
    update_node(team_id, default_tags={"team": "alpha"})
    assert is_metadata_stale("lib-1")
