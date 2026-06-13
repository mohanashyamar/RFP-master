"""Node merge helpers for platform design compilation."""

from __future__ import annotations

from local_rag.workspace.org import node_org_id
from local_rag.workspace.schema import StructureNode, WorkspaceManifest


def stamp_org_id_on_nodes(nodes: list[StructureNode], org_id: str) -> None:
    for node in nodes:
        if not node.org_id:
            node.org_id = org_id


def partition_nodes_for_merge(
    ws: WorkspaceManifest,
    *,
    org_id: str,
    new_ids: set[str],
    library_types: set[str],
) -> tuple[list[StructureNode], set[str]]:
    kept_nodes: list[StructureNode] = []
    replaced_ids: set[str] = set()
    for node in ws.nodes:
        resolved = node.org_id or node_org_id(node, ws)
        if resolved != org_id:
            kept_nodes.append(node)
            continue
        if node.project_id and node.type in library_types and node.id not in new_ids:
            kept_nodes.append(node)
            continue
        replaced_ids.add(node.id)
    return kept_nodes, replaced_ids


def reparent_kept_nodes(
    kept_nodes: list[StructureNode],
    *,
    replaced_ids: set[str],
    new_root: StructureNode | None,
) -> None:
    if new_root is None:
        return
    for node in kept_nodes:
        if node.parent_id in replaced_ids:
            node.parent_id = new_root.id


def sync_org_display_name(
    ws: WorkspaceManifest,
    *,
    org_id: str,
    new_root: StructureNode | None,
) -> None:
    if new_root is None:
        return
    record = ws.organization_by_id(org_id)
    if record is not None:
        record.display_name = new_root.display_name
