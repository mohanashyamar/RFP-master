"""Per-organization vector store paths and project scope resolution."""

from __future__ import annotations

import shutil
from pathlib import Path

from local_rag.workspace.loader import load_workspace, workspace_root
from local_rag.workspace.org import node_org_id
from local_rag.workspace.schema import WorkspaceManifest

ORG_VECTOR_PATH_TEMPLATE = "projects/_workspace/orgs/{org_id}/vector_db"
LEGACY_VECTOR_PATH_TEMPLATE = "projects/{project_id}/vector_db"


def org_workspace_dir(org_id: str) -> Path:
    return workspace_root() / "orgs" / org_id


def org_vector_db_path(org_id: str) -> Path:
    return org_workspace_dir(org_id) / "vector_db"


def org_vector_db_path_relative(org_id: str) -> str:
    return ORG_VECTOR_PATH_TEMPLATE.replace("{org_id}", org_id)


def org_collection_name(org_id: str) -> str:
    return f"{org_id.replace('-', '_')}_kb"


def ensure_org_vector_store(org_id: str) -> Path:
    path = org_vector_db_path(org_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def remove_org_workspace(org_id: str) -> None:
    root = org_workspace_dir(org_id)
    if root.is_dir():
        shutil.rmtree(root, ignore_errors=True)


def structure_node_for_project(
    project_id: str,
    manifest: WorkspaceManifest | None = None,
) -> tuple[str | None, str | None]:
    """Return ``(org_id, structure_node_id)`` for a collection ``project_id``."""
    ws = manifest or load_workspace()
    for node in ws.nodes:
        if node.project_id == project_id:
            oid = node.org_id or node_org_id(node, ws)
            return oid, node.id
    return None, None


def resolve_project_org_context(project_id: str) -> tuple[str | None, str | None]:
    return structure_node_for_project(project_id)


def org_index_block(org_id: str, *, provider: str = "chroma") -> dict[str, str]:
    return {
        "backend": provider,
        "path": org_vector_db_path_relative(org_id),
        "collection": org_collection_name(org_id),
    }


def resolve_vector_index_for_project(
    project_id: str,
    manifest_index: dict | None = None,
) -> dict[str, str]:
    """
    Prefer org-unified store when configured or present on disk; else legacy per-project path.
    """
    org_id, _node_id = resolve_project_org_context(project_id)
    if org_id is None:
        from local_rag.org.context import get_active_org_id
        from local_rag.workspace.org import project_ids_for_org

        active_org = get_active_org_id()
        if active_org and project_id in project_ids_for_org(active_org):
            org_id = active_org
            _node_id = structure_node_for_project(project_id)[1]
    index = manifest_index if isinstance(manifest_index, dict) else {}
    if org_id:
        org_path = org_vector_db_path(org_id)
        raw_path = str(index.get("path", "") or "")
        uses_org_template = "{org_id}" in raw_path or "_workspace/orgs/" in raw_path
        if uses_org_template or org_path.is_dir():
            return org_index_block(org_id, provider=str(index.get("backend", "chroma")))
    legacy_path = str(index.get("path", "") or LEGACY_VECTOR_PATH_TEMPLATE.replace(
        "{project_id}", project_id,
    ))
    if "{project_id}" in legacy_path:
        legacy_path = legacy_path.replace("{project_id}", project_id)
    collection = str(
        index.get("collection", f"{project_id.replace('-', '_')}_kb"),
    )
    return {
        "backend": str(index.get("backend", "chroma")),
        "path": legacy_path,
        "collection": collection,
    }
