"""Platform design compilation helpers."""

from __future__ import annotations

from local_rag.workspace.migrate import DEFAULT_ORG_ID
from local_rag.workspace.org import node_org_id
from local_rag.workspace.schema import OrganizationRecord, StructureNode, WorkspaceManifest


def resolve_compile_org_id(
    ws: WorkspaceManifest,
    new_nodes: list[StructureNode],
    org_id: str | None,
) -> str | None:
    if org_id:
        return org_id
    for node in new_nodes:
        if node.org_id:
            return node.org_id
    if ws.organizations:
        return ws.organizations[0].id
    return None


def ensure_organization_record(
    ws: WorkspaceManifest,
    oid: str,
    new_nodes: list[StructureNode],
) -> None:
    if ws.organization_by_id(oid) is not None:
        return
    root_name = "My Organization"
    root = next((n for n in new_nodes if n.parent_id is None), None)
    if root:
        root_name = root.display_name
    ws.organizations.append(
        OrganizationRecord(id=oid, display_name=root_name, storage_profile="local"),
    )


def _library_types(ws: WorkspaceManifest) -> set[str]:
    return set((ws.structure_schema or {}).get("library_types") or ["library", "collection"])


def merge_platform_nodes(
    ws: WorkspaceManifest,
    new_nodes: list[StructureNode],
    oid: str,
) -> None:
    """Merge platform structure nodes without dropping workspace-managed libraries."""
    for node in new_nodes:
        if not node.org_id:
            node.org_id = oid
    new_ids = {node.id for node in new_nodes}
    library_types = _library_types(ws)
    replaced_ids: set[str] = set()
    kept_nodes: list[StructureNode] = []
    for node in ws.nodes:
        resolved = node.org_id or node_org_id(node, ws)
        if resolved != oid:
            kept_nodes.append(node)
            continue
        if node.project_id and node.type in library_types and node.id not in new_ids:
            kept_nodes.append(node)
            continue
        replaced_ids.add(node.id)
    new_root = next((n for n in new_nodes if n.parent_id is None), None)
    if new_root is not None:
        for node in kept_nodes:
            if node.parent_id in replaced_ids:
                node.parent_id = new_root.id
    ws.nodes = kept_nodes + new_nodes
    if new_root:
        record = ws.organization_by_id(oid)
        if record is not None:
            record.display_name = new_root.display_name


def compile_org_id_for_platform(
    ws: WorkspaceManifest,
    new_nodes: list[StructureNode],
    org_id: str | None,
) -> str:
    return resolve_compile_org_id(ws, new_nodes, org_id) or DEFAULT_ORG_ID


def library_project_ids(
    ws: WorkspaceManifest,
    new_nodes: list[StructureNode],
) -> list[str]:
    library_types = _library_types(ws)
    seen: set[str] = set()
    ordered: list[str] = []
    for node in list(new_nodes) + list(ws.nodes):
        if node.type not in library_types or not node.project_id:
            continue
        pid = str(node.project_id)
        if pid in seen:
            continue
        seen.add(pid)
        ordered.append(pid)
    return ordered
