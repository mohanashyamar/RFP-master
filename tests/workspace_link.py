"""Link a project into an isolated workspace so org-scoped index paths resolve."""

from __future__ import annotations

from pathlib import Path

from local_rag.workspace.loader import clear_workspace_cache
from local_rag.workspace.operations import add_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION


def link_project_to_org(
    monkeypatch,
    projects: Path,
    project_id: str,
    *,
    org_id: str = "org-a",
) -> str:
    """Create ``org_id`` and attach ``project_id`` as a collection. Returns the org id."""
    workspace = projects / "_workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: workspace)
    clear_workspace_cache()
    _, _, root = create_organization(display_name=org_id, org_id=org_id)
    add_node(
        node_type=NODE_COLLECTION,
        display_name=project_id,
        parent_id=root.id,
        project_id=project_id,
    )
    return org_id
