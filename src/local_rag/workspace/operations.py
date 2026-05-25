"""Structure tree mutations."""

from __future__ import annotations

from typing import Any

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.project.loader import load_manifest, save_manifest
from local_rag.workspace.loader import load_workspace, save_workspace
from local_rag.workspace.project_factory import (
    create_collection_project,
    delete_collection_project,
    unique_project_id,
)
from local_rag.workspace.schema import (
    NODE_COLLECTION,
    NODE_DIVISION,
    NODE_ORGANIZATION,
    NODE_TEAM,
    StructureNode,
    WorkspaceManifest,
    new_node_id,
)
from local_rag.workspace.structure_rules import build_structure_rules
from local_rag.workspace.validator import validate_move, validate_workspace


def _collect_project_ids(manifest: WorkspaceManifest) -> set[str]:
    return {n.project_id for n in manifest.nodes if n.project_id and manifest.is_library_node(n)}


def _is_library_type(manifest: WorkspaceManifest, node_type: str) -> bool:
    return node_type in manifest.library_types()


def _descendant_ids(manifest: WorkspaceManifest, node_id: str) -> set[str]:
    out: set[str] = set()
    stack = [node_id]
    while stack:
        current = stack.pop()
        for child in manifest.children_of(current):
            out.add(child.id)
            stack.append(child.id)
    return out


def _ancestor_tags(manifest: WorkspaceManifest, node_id: str | None) -> dict[str, str]:
    tags: dict[str, str] = {}
    current = node_id
    by_id = {n.id: n for n in manifest.nodes}
    while current:
        node = by_id.get(current)
        if node is None:
            break
        for key, value in (node.default_tags or {}).items():
            if key and value and key not in tags:
                tags[key] = str(value).strip()
        current = node.parent_id
    return tags


def build_structure_response(manifest: WorkspaceManifest) -> dict[str, Any]:
    nodes_out: list[dict[str, Any]] = []
    for node in manifest.nodes:
        item = node.to_dict()
        if manifest.is_library_node(node) and node.project_id:
            proj = load_manifest(node.project_id)
            if proj is not None:
                fp = proj.index_fingerprint or {}
                item["summary"] = {
                    "chunk_count": fp.get("chunk_count", 0),
                    "last_indexed": fp.get("ingested_at"),
                    "status": "indexed" if fp.get("ingested_at") else "empty",
                }
            else:
                item["summary"] = {"status": "missing_manifest"}
        nodes_out.append(item)
    return {
        "organization": dict(manifest.organization),
        "nodes": nodes_out,
        "tree": _nested_tree(manifest),
        "rules": build_structure_rules(manifest),
    }


def _nested_tree(manifest: WorkspaceManifest) -> list[dict[str, Any]]:
    def build(parent_id: str | None) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for node in manifest.children_of(parent_id):
            entry = {
                "id": node.id,
                "type": node.type,
                "display_name": node.display_name,
                "project_id": node.project_id,
                "children": build(node.id),
            }
            result.append(entry)
        return result
    return build(None)


def register_existing_collection_node(
    *,
    project_id: str,
    display_name: str,
    parent_id: str | None,
    node_type: str = NODE_COLLECTION,
) -> StructureNode | None:
    """Attach a workspace leaf for a project whose manifest already exists on disk."""
    manifest = load_workspace()
    if any(n.project_id == project_id for n in manifest.nodes if n.project_id):
        return None
    siblings = manifest.children_of(parent_id if parent_id else None)
    node = StructureNode(
        id=new_node_id(),
        type=node_type,
        display_name=display_name.strip(),
        parent_id=parent_id or None,
        sort_order=len(siblings),
        project_id=project_id,
        default_tags=_ancestor_tags(manifest, parent_id),
    )
    if not _is_library_type(manifest, node_type):
        raise ValueError(f"Node type {node_type!r} is not a library type in this workspace.")
    manifest.nodes.append(node)
    issues = validate_workspace(manifest)
    if any(i.severity == "block" for i in issues):
        raise ValueError(issues[0].message)
    save_workspace(manifest)
    return node


def add_node(
    *,
    node_type: str,
    display_name: str,
    parent_id: str,
    project_id: str | None = None,
    search_stack: str | None = None,
) -> tuple[WorkspaceManifest, StructureNode]:
    manifest = load_workspace()
    parent = manifest.node_by_id(parent_id)
    if parent is None and parent_id:
        raise ValueError(f"Parent not found: {parent_id}")
    siblings = manifest.children_of(parent_id if parent_id else None)
    sort_order = len(siblings)
    node = StructureNode(
        id=new_node_id(),
        type=node_type,
        display_name=display_name.strip(),
        parent_id=parent_id or None,
        sort_order=sort_order,
    )
    if _is_library_type(manifest, node_type):
        existing = _collect_project_ids(manifest)
        pid = project_id or unique_project_id(display_name, existing)
        node.project_id = pid
        node.default_tags = _ancestor_tags(manifest, parent_id)
        manifest.nodes.append(node)
        issues = validate_workspace(manifest)
        if any(i.severity == "block" for i in issues):
            raise ValueError(issues[0].message)
        save_workspace(manifest)
        create_collection_project(node, search_stack=search_stack)
        return manifest, node
    manifest.nodes.append(node)
    issues = validate_workspace(manifest)
    if any(i.severity == "block" for i in issues):
        raise ValueError(issues[0].message)
    save_workspace(manifest)
    return manifest, node


def update_node(
    node_id: str,
    *,
    display_name: str | None = None,
    default_tags: dict[str, str] | None = None,
    sort_order: int | None = None,
) -> StructureNode:
    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        raise ValueError(f"Node not found: {node_id}")
    if display_name is not None:
        node.display_name = display_name.strip()
    if default_tags is not None:
        node.default_tags = {str(k): str(v) for k, v in default_tags.items() if v}
    if sort_order is not None:
        node.sort_order = sort_order
    if manifest.is_library_node(node) and node.project_id and display_name is not None:
        proj = load_manifest(node.project_id)
        if proj is not None:
            proj.display_name = node.display_name
            save_manifest(proj)
    save_workspace(manifest)
    return node


def move_node(
    node_id: str,
    *,
    parent_id: str | None,
    sort_order: int | None = None,
) -> StructureNode:
    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        raise ValueError(f"Node not found: {node_id}")
    if node.type == NODE_ORGANIZATION:
        raise ValueError("Cannot move the organization root.")
    move_issues = validate_move(manifest, node_id, parent_id)
    if any(i.severity == "block" for i in move_issues):
        raise ValueError(move_issues[0].message)
    node.parent_id = parent_id
    if sort_order is not None:
        node.sort_order = sort_order
    else:
        node.sort_order = len(manifest.children_of(parent_id))
    if manifest.is_library_node(node):
        node.default_tags = _ancestor_tags(manifest, parent_id)
    save_workspace(manifest)
    return node


def delete_node(
    node_id: str,
    *,
    cascade: bool = False,
    hard_project: bool = False,
) -> list[str]:
    """Delete node; returns removed project_ids when collections deleted."""
    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        raise ValueError(f"Node not found: {node_id}")
    if node.type == NODE_ORGANIZATION:
        raise ValueError("Cannot delete the organization root.")
    removed_projects: list[str] = []
    to_remove = {node_id} | _descendant_ids(manifest, node_id)
    if not cascade:
        children = manifest.children_of(node_id)
        if children:
            raise ValueError("Node has children. Use cascade=true to delete the subtree.")
    for nid in to_remove:
        n = manifest.node_by_id(nid)
        if n and manifest.is_library_node(n) and n.project_id:
            removed_projects.append(n.project_id)
            if hard_project:
                delete_collection_project(n.project_id, hard=True)
            elif cascade:
                delete_collection_project(n.project_id, hard=False)
    manifest.nodes = [n for n in manifest.nodes if n.id not in to_remove]
    save_workspace(manifest)
    return removed_projects


def collection_project_ids_for_scope(node_id: str) -> list[str]:
    """Return project_ids for a collection leaf or all descendant collections."""
    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        return []
    if manifest.is_library_node(node) and node.project_id:
        return [node.project_id]
    ids: list[str] = []
    for desc_id in _descendant_ids(manifest, node_id) | {node_id}:
        n = manifest.node_by_id(desc_id)
        if n and manifest.is_library_node(n) and n.project_id:
            ids.append(n.project_id)
    return sorted(set(ids))


def update_organization(
    *,
    display_name: str | None = None,
    storage_profile: str | None = None,
) -> dict[str, Any]:
    manifest = load_workspace()
    org = manifest.organization
    root = manifest.root()
    if display_name is not None:
        org["display_name"] = display_name.strip()
        if root is not None:
            root.display_name = display_name.strip()
    if storage_profile is not None:
        org["storage_profile"] = storage_profile.strip()
    save_workspace(manifest)
    return dict(org)
