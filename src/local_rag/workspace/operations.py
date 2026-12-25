"""Structure tree mutations."""

from __future__ import annotations

from typing import Any

from local_rag.logger import log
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
from local_rag.workspace.structure_floating import (
    STRUCTURE_FLOATING_TAG,
    clear_structure_floating,
    is_structure_floating,
    mark_structure_floating,
)
from local_rag.workspace.structure_rules import build_structure_rules
from local_rag.workspace.operations_helpers import (
    node_dict_with_summary,
    organization_meta_for_response,
    retag_projects_after_structure_change,
    validate_manifest_or_raise,
)
from local_rag.workspace.validator import validate_move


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
            if key == STRUCTURE_FLOATING_TAG:
                continue
            if key and value and key not in tags:
                tags[key] = str(value).strip()
        current = node.parent_id
    return tags


def _library_default_tags(
    manifest: WorkspaceManifest,
    node: StructureNode,
    parent_id: str | None,
) -> dict[str, str]:
    """Inherit ancestor tags for libraries; keep floating marker when detached."""
    tags = _ancestor_tags(manifest, parent_id)
    if is_structure_floating(node):
        tags[STRUCTURE_FLOATING_TAG] = "true"
    else:
        tags.pop(STRUCTURE_FLOATING_TAG, None)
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
        nodes_out.append(node_dict_with_summary(manifest, node))
    scoped_orgs = (
        [o.to_dict() for o in manifest.organizations if o.id == org_id]
        if org_id is not None
        else organizations_payload(manifest)
    )
    return {
        "organization": organization_meta_for_response(manifest, org_id),
        "organizations": scoped_orgs,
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
    validate_manifest_or_raise(manifest)
    save_workspace(manifest)
    return node


def _append_grouping_or_library_node(
    manifest: WorkspaceManifest,
    node: StructureNode,
    *,
    node_type: str,
    parent_id: str,
    project_id: str | None,
    embedding_model: str | None,
    reranker_model: str | None,
) -> tuple[WorkspaceManifest, StructureNode]:
    if _is_library_type(manifest, node_type):
        existing = _collect_project_ids(manifest)
        pid = project_id or unique_project_id(node.display_name, existing)
        node.project_id = pid
        node.default_tags = _ancestor_tags(manifest, parent_id)
        manifest.nodes.append(node)
        validate_manifest_or_raise(manifest)
        save_workspace(manifest)
        if load_manifest(pid) is None:
            create_collection_project(
                node,
                embedding_model=embedding_model,
                reranker_model=reranker_model,
            )
        return manifest, node
    manifest.nodes.append(node)
    validate_manifest_or_raise(manifest)
    save_workspace(manifest)
    return manifest, node


def add_node(
    *,
    node_type: str,
    display_name: str,
    parent_id: str,
    project_id: str | None = None,
    embedding_model: str | None = None,
    reranker_model: str | None = None,
) -> tuple[WorkspaceManifest, StructureNode]:
    from local_rag.workspace.structure_rules import can_place_under

    manifest = load_workspace()
    parent = manifest.node_by_id(parent_id)
    if parent is None and parent_id:
        raise ValueError(f"Parent not found: {parent_id}")
    parent_type = parent.type if parent else None
    if not can_place_under(manifest, child_type=node_type, parent_type=parent_type):
        raise ValueError(f"Cannot place {node_type} under {parent_type or 'root'}.")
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
    return _append_grouping_or_library_node(
        manifest,
        node,
        node_type=node_type,
        parent_id=parent_id,
        project_id=project_id,
        embedding_model=embedding_model,
        reranker_model=reranker_model,
    )


def update_node(
    node_id: str,
    *,
    display_name: str | None = None,
    default_tags: dict[str, str] | None = None,
    sort_order: int | None = None,
    permissions: dict[str, Any] | None = None,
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
    affected_perm_projects: list[str] = []
    if permissions is not None:
        new_perms = dict(permissions) if permissions else {}
        if new_perms != (node.permissions or {}):
            node.permissions = new_perms
            if manifest.is_library_node(node) and node.project_id:
                affected_perm_projects = [node.project_id]
            else:
                affected_perm_projects = descendant_collection_project_ids(node_id)
            if affected_perm_projects:
                mark_metadata_stale(affected_perm_projects)
        else:
            node.permissions = new_perms
    if manifest.is_library_node(node) and node.project_id and display_name is not None:
        proj = load_manifest(node.project_id)
        if proj is not None:
            proj.display_name = node.display_name
            save_manifest(proj)
    save_workspace(manifest)
    if affected_perm_projects:
        retag_projects_after_structure_change(affected_perm_projects)
        try:
            from local_rag.index.cache_invalidation import invalidate_kb_caches
            from local_rag.vectorstore.revision import bump_kb_revision_marker

            bump_kb_revision_marker()
            invalidate_kb_caches()
        except Exception as exc:
            log.warning("KB cache invalidation after permission change failed: %s", exc)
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
    if new_parent is not None:
        from local_rag.workspace.org import node_org_id

        source_org = node_org_id(node, manifest)
        target_org = node_org_id(new_parent, manifest)
        if source_org and target_org and source_org != target_org:
            from local_rag.org.isolation import OrgIsolationError

            log.warning(
                "[security] Cross-org node move rejected node=%s org=%s target_org=%s",
                node_id,
                source_org,
                target_org,
            )
            raise OrgIsolationError("Cannot move a node across organization boundaries.")
    if parent_id is None:
        raise ValueError(
            "Cannot move a node without a parent. Remove the hierarchy link instead."
        )
    if node.parent_id == parent_id and sort_order is None:
        return node
    move_issues = validate_move(manifest, node_id, parent_id)
    if any(i.severity == "block" for i in move_issues):
        raise ValueError(move_issues[0].message)
    node.parent_id = parent_id
    clear_structure_floating(node)
    if sort_order is not None:
        node.sort_order = sort_order
    else:
        node.sort_order = len(manifest.children_of(parent_id))
    affected_projects = _affected_projects_after_move(manifest, node, node_id, parent_id)
    save_workspace(manifest)
    retag_projects_after_structure_change(affected_projects)
    return node


def detach_node(node_id: str) -> StructureNode:
    """Remove parent link; node stays on canvas until connected elsewhere."""
    from local_rag.ingest.running_registry import assert_structure_change_allowed_for_node

    assert_structure_change_allowed_for_node(node_id)
    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        raise ValueError(f"Node not found: {node_id}")
    if node.type == NODE_ORGANIZATION:
        raise ValueError("Cannot detach the organization root.")
    if node.parent_id is None:
        if not is_structure_floating(node):
            mark_structure_floating(node)
            save_workspace(manifest)
        return node
    node.parent_id = None
    mark_structure_floating(node)
    affected_projects = _affected_projects_after_move(manifest, node, node_id, None)
    mark_structure_floating(node)
    save_workspace(manifest)
    retag_projects_after_structure_change(affected_projects)
    return node


def _affected_projects_after_move(
    manifest: WorkspaceManifest,
    node: StructureNode,
    node_id: str,
    parent_id: str | None,
) -> list[str]:
    affected: list[str] = []
    if manifest.is_library_node(node):
        node.default_tags = _library_default_tags(manifest, node, parent_id)
        if node.project_id:
            affected.append(node.project_id)
        return affected
    for desc_id in _descendant_ids(manifest, node_id):
        child = manifest.node_by_id(desc_id)
        if child and manifest.is_library_node(child) and child.project_id:
            child.default_tags = _library_default_tags(manifest, child, child.parent_id)
            affected.append(child.project_id)
    return affected


def _require_cascade_for_children(node: StructureNode, manifest: WorkspaceManifest) -> None:
    children = manifest.children_of(node.id)
    if not children:
        return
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


def _purge_collections_for_nodes(
    manifest: WorkspaceManifest,
    node_ids: set[str],
    *,
    cascade: bool,
    hard_project: bool,
) -> list[str]:
    removed_projects: list[str] = []
    for nid in node_ids:
        n = manifest.node_by_id(nid)
        if not (n and manifest.is_library_node(n) and n.project_id):
            continue
        removed_projects.append(n.project_id)
        from local_rag.org.metadata_ops import purge_project_chunks

        purge_project_chunks(n.project_id)
        if hard_project:
            delete_collection_project(n.project_id, hard=True)
        elif cascade:
            delete_collection_project(n.project_id, hard=False)
    return removed_projects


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
    to_remove = {node_id} | _descendant_ids(manifest, node_id)
    if not cascade:
        _require_cascade_for_children(node, manifest)
    removed_projects = _purge_collections_for_nodes(
        manifest,
        to_remove,
        cascade=cascade,
        hard_project=hard_project,
    )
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
