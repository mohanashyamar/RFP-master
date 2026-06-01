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


def merge_platform_nodes(
    ws: WorkspaceManifest,
    new_nodes: list[StructureNode],
    oid: str,
) -> None:
    for node in new_nodes:
        if not node.org_id:
            node.org_id = oid
    kept_nodes: list[StructureNode] = []
    for node in ws.nodes:
        resolved = node.org_id or node_org_id(node, ws)
        if resolved != oid:
            kept_nodes.append(node)
    ws.nodes = kept_nodes + new_nodes
    root = next((n for n in new_nodes if n.parent_id is None), None)
    if root:
        record = ws.organization_by_id(oid)
        if record is not None:
            record.display_name = root.display_name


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
    library_types = set((ws.structure_schema or {}).get("library_types") or ["library"])
    return [
        node.project_id
        for node in new_nodes
        if node.type in library_types and node.project_id
    ]
