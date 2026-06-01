"""Shared workspace fixtures with automatic org teardown."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from local_rag.workspace.loader import clear_workspace_cache, workspace_path
from local_rag.workspace.org import create_organization, delete_organization
from local_rag.workspace.operations import add_node
from local_rag.workspace.schema import NODE_COLLECTION, NODE_DIVISION, NODE_TEAM


@dataclass
class WorkspaceHierarchy:
    org_id: str
    root_node_id: str
    project_id: str | None = None
    node_ids: list[str] = field(default_factory=list)


@pytest.fixture
def workspace_hierarchy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[WorkspaceHierarchy]:
    """Isolated workspace with one org; tears down org tree and Chroma collections."""
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    import local_rag.org_registry as org_reg_mod
    import local_rag.project_registry as proj_reg_mod

    org_reg_mod._org_registry = None
    proj_reg_mod._registry = None
    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()

    org_slug = "test-org"
    _, _record, root = create_organization(display_name="Test Org", org_id=org_slug)
    ctx = WorkspaceHierarchy(org_id=org_slug, root_node_id=root.id)
    yield ctx

    clear_workspace_cache()
    try:
        delete_organization(org_slug, hard_projects=True)
    except ValueError:
        pass
    if os.getenv("CHROMA_HOST", "").strip():
        from local_rag.vectorstore.chroma_client import purge_org_chroma

        purge_org_chroma(org_slug)


@pytest.fixture
def workspace_hierarchy_with_collection(
    workspace_hierarchy: WorkspaceHierarchy,
) -> WorkspaceHierarchy:
    """Org with one collection node linked to a new project manifest."""
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import new_project_manifest

    project_id = "lib-test"
    save_manifest(
        new_project_manifest(project_id, org_id=workspace_hierarchy.org_id),
    )
    _manifest, coll_node, _ = add_node(
        node_type=NODE_COLLECTION,
        display_name="Test Lib",
        parent_id=workspace_hierarchy.root_node_id,
        project_id=project_id,
    )
    workspace_hierarchy.project_id = project_id
    workspace_hierarchy.node_ids.append(coll_node.id)
    return workspace_hierarchy


def add_division_team_collection(
    hierarchy: WorkspaceHierarchy,
    *,
    project_id: str = "lib-branch",
) -> str:
    """Add division → team → collection under the org root; returns collection project_id."""
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import new_project_manifest

    save_manifest(new_project_manifest(project_id, org_id=hierarchy.org_id))
    _m, div, _ = add_node(
        node_type=NODE_DIVISION,
        display_name="Division",
        parent_id=hierarchy.root_node_id,
    )
    hierarchy.node_ids.append(div.id)
    _m, team, _ = add_node(
        node_type=NODE_TEAM,
        display_name="Team",
        parent_id=div.id,
    )
    hierarchy.node_ids.append(team.id)
    _m, coll, _ = add_node(
        node_type=NODE_COLLECTION,
        display_name="Collection",
        parent_id=team.id,
        project_id=project_id,
    )
    hierarchy.node_ids.append(coll.id)
    hierarchy.project_id = project_id
    return project_id
