"""Floating structure nodes: hierarchy link removed, not yet placed under a parent."""

from __future__ import annotations

from local_rag.workspace.schema import NODE_ORGANIZATION, StructureNode, WorkspaceManifest

STRUCTURE_FLOATING_TAG = "_structure_floating"


def is_structure_floating(node: StructureNode) -> bool:
    value = node.default_tags.get(STRUCTURE_FLOATING_TAG)
    if value is True:
        return True
    if value is None:
        return False
    return str(value).strip().lower() == "true"


def mark_structure_floating(node: StructureNode) -> None:
    node.default_tags[STRUCTURE_FLOATING_TAG] = "true"


def clear_structure_floating(node: StructureNode) -> None:
    node.default_tags.pop(STRUCTURE_FLOATING_TAG, None)


def is_unplaced_node(node: StructureNode) -> bool:
    if node.type == NODE_ORGANIZATION:
        return False
    return node.parent_id is None or is_structure_floating(node)


def list_unplaced_nodes(
    manifest: WorkspaceManifest,
    *,
    org_id: str | None = None,
) -> list[StructureNode]:
    out: list[StructureNode] = []
    for node in manifest.nodes:
        if org_id is not None and node.org_id != org_id:
            continue
        if is_unplaced_node(node):
            out.append(node)
    return out


def unplaced_count(manifest: WorkspaceManifest, *, org_id: str | None = None) -> int:
    return len(list_unplaced_nodes(manifest, org_id=org_id))
