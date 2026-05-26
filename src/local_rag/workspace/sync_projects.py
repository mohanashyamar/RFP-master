"""Idempotent sync of disk projects into workspace structure."""

from __future__ import annotations

from local_rag.project.loader import list_projects, load_manifest
from local_rag.workspace.loader import load_workspace, save_workspace
from local_rag.workspace.migrate import DEFAULT_ORG_ID
from local_rag.workspace.schema import NODE_COLLECTION, NODE_ORGANIZATION, StructureNode, new_node_id


def sync_projects_into_workspace(
    *,
    org_display_name: str | None = None,
    org_id: str = DEFAULT_ORG_ID,
    migrate_legacy: bool = False,
) -> dict:
    """
    Add collection nodes for every ``projects/*/kb.project.yaml`` missing from workspace.

    Does not remove or move existing nodes.
    """
    manifest = load_workspace(create_if_missing=True)
    if org_display_name:
        from local_rag.workspace.org import update_organization_record
        try:
            update_organization_record(org_id, display_name=org_display_name)
            manifest = load_workspace()
        except ValueError:
            pass
    root = manifest.org_root(org_id)
    if root is None:
        from local_rag.workspace.migrate import adopt_legacy_projects
        manifest = adopt_legacy_projects(org_display_name or "Organization")
        save_workspace(manifest)
        return {"added": len(list_projects()), "skipped": 0, "total_nodes": len(manifest.nodes)}
    linked = {n.project_id for n in manifest.nodes if n.project_id}
    added = 0
    skipped = 0
    sort_base = max((n.sort_order for n in manifest.nodes if n.parent_id == root.id), default=-1) + 1
    for idx, project_id in enumerate(list_projects()):
        if project_id in linked:
            skipped += 1
            continue
        pm = load_manifest(project_id)
        display = pm.display_name if pm else project_id
        manifest.nodes.append(StructureNode(
            id=new_node_id(),
            type=NODE_COLLECTION,
            display_name=display,
            parent_id=root.id,
            sort_order=sort_base + idx,
            project_id=project_id,
            org_id=org_id,
        ))
        added += 1
    if added:
        save_workspace(manifest)
    migrate_result: dict[str, int] | None = None
    if migrate_legacy and (added or skipped):
        from local_rag.org.migrate import migrate_org_from_legacy
        migrate_result = migrate_org_from_legacy(org_id)
    out = {"added": added, "skipped": skipped, "total_nodes": len(manifest.nodes), "org_id": org_id}
    if migrate_result is not None:
        out["migrate"] = migrate_result
    return out
