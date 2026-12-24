"""duplicate_project registers the clone in workspace.yaml."""

from __future__ import annotations

import pytest

from local_rag.project.loader import duplicate_project, load_manifest, new_project_manifest, save_manifest
from local_rag.workspace.loader import load_workspace, save_workspace
from local_rag.workspace.operations import register_existing_collection_node
from local_rag.workspace.schema import (
    NODE_COLLECTION,
    NODE_DIVISION,
    NODE_ORGANIZATION,
    NODE_TEAM,
    OrganizationRecord,
    StructureNode,
    new_node_id,
)


@pytest.fixture
def project_roots(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr(
        "local_rag.project.context._active_file",
        lambda: projects / ".active_project",
    )
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path))
    ws_dir = projects / "_workspace"
    ws_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws_dir)
    from local_rag.workspace.loader import clear_workspace_cache, save_workspace
    from local_rag.workspace.schema import WorkspaceManifest

    clear_workspace_cache()
    save_workspace(WorkspaceManifest(
        schema_version=3,
        organization={},
        organizations=[],
        nodes=[],
        structure_schema={"node_types": ["organization", "division", "team", "collection"]},
    ))
    return projects


def _seed_org_and_collection(ws, *, project_id: str, display_name: str) -> str:
    org_id = new_node_id()
    div_id = new_node_id()
    team_id = new_node_id()
    if not any(org.id == "org-dup" for org in ws.organizations):
        ws.organizations.append(OrganizationRecord(id="org-dup", display_name="Org"))
    ws.nodes.extend([
        StructureNode(
            id=org_id,
            type=NODE_ORGANIZATION,
            display_name="Org",
            parent_id=None,
            sort_order=0,
            org_id="org-dup",
        ),
        StructureNode(id=div_id, type=NODE_DIVISION, display_name="Div", parent_id=org_id, sort_order=0),
        StructureNode(id=team_id, type=NODE_TEAM, display_name="Team", parent_id=div_id, sort_order=0),
        StructureNode(
            id=new_node_id(),
            type=NODE_COLLECTION,
            display_name=display_name,
            parent_id=team_id,
            sort_order=0,
            project_id=project_id,
        ),
    ])
    save_workspace(ws)
    return team_id


def test_duplicate_project_adds_workspace_node(project_roots) -> None:
    source_id = "source-kb"
    save_manifest(new_project_manifest(source_id, display_name="Source"))
    ws = load_workspace()
    team_id = _seed_org_and_collection(ws, project_id=source_id, display_name="Source")
    dup = duplicate_project(source_id, "source-kb-copy", display_name="Source Copy")
    assert dup.project_id == "source-kb-copy"
    ws_after = load_workspace()
    copy_nodes = [
        n for n in ws_after.nodes
        if n.project_id == "source-kb-copy"
    ]
    assert len(copy_nodes) == 1
    assert copy_nodes[0].parent_id == team_id
    assert load_manifest("source-kb-copy") is not None


def test_register_existing_collection_node_idempotent(project_roots) -> None:
    pid = "solo-kb"
    save_manifest(new_project_manifest(pid, display_name="Solo"))
    save_manifest(new_project_manifest("other-kb", display_name="Other"))
    ws = load_workspace()
    team_id = _seed_org_and_collection(ws, project_id="other-kb", display_name="Other")
    first = register_existing_collection_node(
        project_id=pid,
        display_name="Solo",
        parent_id=team_id,
    )
    second = register_existing_collection_node(
        project_id=pid,
        display_name="Solo",
        parent_id=team_id,
    )
    assert first is not None
    assert second is None
