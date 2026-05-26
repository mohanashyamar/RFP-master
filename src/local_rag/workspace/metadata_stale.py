"""Track collection projects whose chunk metadata may be out of sync with structure."""

from __future__ import annotations

from local_rag.workspace.loader import load_workspace, save_workspace


def stale_project_ids() -> set[str]:
    manifest = load_workspace()
    return set(manifest.metadata_stale_projects)


def is_metadata_stale(project_id: str) -> bool:
    return project_id in stale_project_ids()


def mark_metadata_stale(project_ids: list[str] | set[str]) -> None:
    if not project_ids:
        return
    manifest = load_workspace()
    merged = set(manifest.metadata_stale_projects) | {str(p) for p in project_ids if p}
    if merged == set(manifest.metadata_stale_projects):
        return
    manifest.metadata_stale_projects = sorted(merged)
    save_workspace(manifest)


def clear_metadata_stale(project_ids: list[str] | set[str]) -> None:
    if not project_ids:
        return
    manifest = load_workspace()
    remove = {str(p) for p in project_ids if p}
    remaining = [p for p in manifest.metadata_stale_projects if p not in remove]
    if remaining == manifest.metadata_stale_projects:
        return
    manifest.metadata_stale_projects = remaining
    save_workspace(manifest)


def _descendant_node_ids(manifest, node_id: str) -> set[str]:
    out: set[str] = set()
    stack = [node_id]
    while stack:
        current = stack.pop()
        for child in manifest.children_of(current):
            out.add(child.id)
            stack.append(child.id)
    return out


def descendant_collection_project_ids(node_id: str) -> list[str]:
    """All collection ``project_id`` values under ``node_id`` (inclusive if collection)."""
    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        return []
    ids = {node_id} | _descendant_node_ids(manifest, node_id)
    out: list[str] = []
    for nid in ids:
        n = manifest.node_by_id(nid)
        if n and manifest.is_library_node(n) and n.project_id:
            out.append(n.project_id)
    return out
