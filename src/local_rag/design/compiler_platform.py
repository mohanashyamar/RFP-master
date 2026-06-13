"""Platform design compilation helpers."""

from __future__ import annotations

from local_rag.workspace.migrate import DEFAULT_ORG_ID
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
    from local_rag.design.compiler_platform_merge import (
        partition_nodes_for_merge,
        reparent_kept_nodes,
        stamp_org_id_on_nodes,
        sync_org_display_name,
    )

    stamp_org_id_on_nodes(new_nodes, oid)
    new_ids = {node.id for node in new_nodes}
    kept_nodes, replaced_ids = partition_nodes_for_merge(
        ws,
        org_id=oid,
        new_ids=new_ids,
        library_types=_library_types(ws),
    )
    new_root = next((node for node in new_nodes if node.parent_id is None), None)
    reparent_kept_nodes(kept_nodes, replaced_ids=replaced_ids, new_root=new_root)
    ws.nodes = kept_nodes + new_nodes
    sync_org_display_name(ws, org_id=oid, new_root=new_root)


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
