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
from local_rag.workspace.org import ensure_node_org_id, organizations_payload
from local_rag.workspace.schema import (
    NODE_COLLECTION,
    NODE_DIVISION,
    NODE_ORGANIZATION,
    NODE_TEAM,
    StructureNode,
    WorkspaceManifest,
    new_node_id,
)
from local_rag.workspace.metadata_stale import (
    clear_metadata_stale,
    descendant_collection_project_ids,
    is_metadata_stale,
    mark_metadata_stale,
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


def build_structure_response(
    manifest: WorkspaceManifest,
    *,
    org_id: str | None = None,
) -> dict[str, Any]:
    nodes_out: list[dict[str, Any]] = []
    visible_nodes = manifest.nodes
    if org_id is not None:
        visible_nodes = manifest.nodes_for_org(org_id)
    for node in visible_nodes:
        item = node.to_dict()
        if manifest.is_library_node(node) and node.project_id:
            proj = load_manifest(node.project_id)
            if proj is not None:
                fp = proj.index_fingerprint or {}
                indexed = bool(fp.get("ingested_at"))
                stale = is_metadata_stale(node.project_id)
                status = "stale" if stale and indexed else ("indexed" if indexed else "empty")
                item["summary"] = {
                    "chunk_count": fp.get("chunk_count", 0),
                    "last_indexed": fp.get("ingested_at"),
                    "status": status,
                    "metadata_stale": stale,
                }
            else:
                item["summary"] = {"status": "missing_manifest", "metadata_stale": False}
        nodes_out.append(item)
    org_meta = dict(manifest.organization)
    if org_id is not None:
        record = manifest.organization_by_id(org_id)
        if record is not None:
            org_meta = record.to_dict()
    return {
        "organization": org_meta,
        "organizations": organizations_payload(manifest),
        "org_id": org_id,
        "nodes": nodes_out,
        "tree": _nested_tree(manifest, org_id=org_id),
        "rules": build_structure_rules(manifest),
    }


def _nested_tree(manifest: WorkspaceManifest, *, org_id: str | None = None) -> list[dict[str, Any]]:
    def build(parent_id: str | None) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for node in manifest.children_of(parent_id, org_id=org_id):
            entry = {
                "id": node.id,
                "type": node.type,
                "display_name": node.display_name,
                "project_id": node.project_id,
                "children": build(node.id),
            }
            result.append(entry)
        return result
    if org_id is not None:
        root = manifest.org_root(org_id)
        if root is None:
            return []
        return build(root.id)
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
    parent_node = manifest.node_by_id(parent_id) if parent_id else None
    org_id = parent_node.org_id if parent_node and parent_node.org_id else None
    if not org_id:
        primary = manifest.primary_organization()
        org_id = primary.id if primary else None
    node = StructureNode(
        id=new_node_id(),
        type=node_type,
        display_name=display_name.strip(),
        parent_id=parent_id or None,
        sort_order=len(siblings),
        project_id=project_id,
        org_id=org_id,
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
    if parent is not None and parent.org_id:
        node.org_id = parent.org_id
    else:
        node.org_id = ensure_node_org_id(node, manifest)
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
        if load_manifest(pid) is None:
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
        if manifest.is_library_node(node) and node.project_id:
            mark_metadata_stale([node.project_id])
        else:
            mark_metadata_stale(descendant_collection_project_ids(node_id))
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
    from local_rag.ingest.running_registry import assert_structure_change_allowed_for_node

    assert_structure_change_allowed_for_node(node_id)
    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        raise ValueError(f"Node not found: {node_id}")
    if node.type == NODE_ORGANIZATION:
        raise ValueError("Cannot move the organization root.")
    new_parent = manifest.node_by_id(parent_id) if parent_id else None
    if new_parent is not None and node.org_id and new_parent.org_id and node.org_id != new_parent.org_id:
        from local_rag.org.isolation import OrgIsolationError

        raise OrgIsolationError("Cannot move a node across organization boundaries.")
    move_issues = validate_move(manifest, node_id, parent_id)
    if any(i.severity == "block" for i in move_issues):
        raise ValueError(move_issues[0].message)
    node.parent_id = parent_id
    if sort_order is not None:
        node.sort_order = sort_order
    else:
        node.sort_order = len(manifest.children_of(parent_id))
    affected_projects: list[str] = []
    if manifest.is_library_node(node):
        node.default_tags = _ancestor_tags(manifest, parent_id)
        if node.project_id:
            affected_projects.append(node.project_id)
    else:
        for desc_id in _descendant_ids(manifest, node_id):
            n = manifest.node_by_id(desc_id)
            if n and manifest.is_library_node(n) and n.project_id:
                n.default_tags = _ancestor_tags(manifest, n.parent_id)
                affected_projects.append(n.project_id)
    save_workspace(manifest)
    if affected_projects:
        unique = sorted(set(affected_projects))
        try:
            from local_rag.org.metadata_ops import retag_project_ids
            retag_project_ids(unique)
            clear_metadata_stale(unique)
        except Exception:
            mark_metadata_stale(unique)
        from local_rag.project.loader import apply_project, load_manifest

        for project_id in unique:
            proj_manifest = load_manifest(project_id)
            if proj_manifest is not None:
                apply_project(proj_manifest, sync_process_runtime=True)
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
        raise ValueError(
            "Cannot delete the organization root from the structure tree. "
            "Remove the whole organization from the Organizations panel instead."
        )
    removed_projects: list[str] = []
    to_remove = {node_id} | _descendant_ids(manifest, node_id)
    if not cascade:
        children = manifest.children_of(node_id)
        if children:
            if node.type == NODE_DIVISION:
                raise ValueError(
                    "Division has child teams or collections. "
                    "Remove or reassign children first, or use cascade=true to delete the subtree."
                )
            if node.type == NODE_TEAM:
                raise ValueError(
                    "Team has child collections. "
                    "Remove collections first, or use cascade=true to delete the subtree."
                )
            raise ValueError("Node has children. Use cascade=true to delete the subtree.")
    for nid in to_remove:
        n = manifest.node_by_id(nid)
        if n and manifest.is_library_node(n) and n.project_id:
            removed_projects.append(n.project_id)
            from local_rag.org.metadata_ops import purge_project_chunks
            purge_project_chunks(n.project_id)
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
    org_id: str | None = None,
) -> dict[str, Any]:
    from local_rag.workspace.org import update_organization_record
    from local_rag.workspace.migrate import DEFAULT_ORG_ID

    oid = org_id or DEFAULT_ORG_ID
    record = update_organization_record(
        oid,
        display_name=display_name,
        storage_profile=storage_profile,
    )
    return record.to_dict()
