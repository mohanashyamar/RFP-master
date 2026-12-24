"""Multi-organization workspace helpers."""

from __future__ import annotations

from typing import Any

from local_rag.workspace.loader import load_workspace, save_workspace
from local_rag.logger import log
from local_rag.workspace.migrate import DEFAULT_STRUCTURE_SCHEMA
from local_rag.workspace.schema import (
    NODE_ORGANIZATION,
    OrganizationRecord,
    StructureNode,
    WorkspaceManifest,
    new_node_id,
    slugify_org_id,
)
from local_rag.workspace.validator import validate_workspace


def list_organizations(manifest: WorkspaceManifest | None = None) -> list[OrganizationRecord]:
    ws = manifest or load_workspace()
    return list(ws.organizations)


def node_org_id(node: StructureNode, manifest: WorkspaceManifest) -> str | None:
    if node.org_id:
        return node.org_id
    if node.parent_id is None and node.type == NODE_ORGANIZATION:
        return None
    current: StructureNode | None = node
    visited: set[str] = set()
    while current is not None:
        if current.org_id:
            return current.org_id
        if current.id in visited:
            return None
        visited.add(current.id)
        if current.parent_id is None:
            return current.org_id
        current = manifest.node_by_id(current.parent_id)
    return None


def project_ids_for_org(org_id: str, manifest: WorkspaceManifest | None = None) -> list[str]:
    from local_rag.workspace.operations import collection_project_ids_for_scope

    ws = manifest or load_workspace()
    root = ws.org_root(org_id)
    if root is None:
        return []
    return collection_project_ids_for_scope(root.id)


def _unique_org_id(display_name: str, manifest: WorkspaceManifest) -> str:
    base = slugify_org_id(display_name)
    candidate = base
    used = {o.id for o in manifest.organizations}
    suffix = 2
    while candidate in used:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def create_organization(
    *,
    display_name: str,
    storage_profile: str = "local",
    org_id: str | None = None,
) -> tuple[WorkspaceManifest, OrganizationRecord, StructureNode]:
    from local_rag.org.storage import validate_org_id_segment

    try:
        # Postgres is the source of truth even when workspace.yaml is absent.
        manifest = load_workspace(create_if_missing=False)
    except FileNotFoundError:
        manifest = WorkspaceManifest(
            schema_version=3,
            organizations=[],
            nodes=[],
            structure_schema=dict(DEFAULT_STRUCTURE_SCHEMA),
        )
    oid = org_id or _unique_org_id(display_name, manifest)
    validate_org_id_segment(oid)
    if manifest.organization_by_id(oid) is not None:
        raise ValueError(f"Organization already exists: {oid}")
    record = OrganizationRecord(
        id=oid,
        display_name=display_name.strip(),
        storage_profile=storage_profile,
    )
    manifest.organizations.append(record)
    root = StructureNode(
        id=new_node_id(),
        type=NODE_ORGANIZATION,
        display_name=record.display_name,
        parent_id=None,
        sort_order=len(manifest.org_roots()),
        org_id=oid,
    )
    manifest.nodes.append(root)
    if not manifest.structure_schema:
        manifest.structure_schema = dict(DEFAULT_STRUCTURE_SCHEMA)
    manifest.schema_version = 3
    manifest._sync_legacy_organization()
    issues = validate_workspace(manifest)
    if any(i.severity == "block" for i in issues):
        raise ValueError(issues[0].message)
    from local_rag.db.postgres import is_postgres_store_enabled

    if is_postgres_store_enabled():
        from local_rag.db.organization_store import ensure_organization

        # Postgres workspace_nodes.org_id FK requires organizations row first.
        ensure_organization(oid, record.display_name)
    save_workspace(manifest)
    from local_rag.design.loader import load_platform_design, save_platform_design
    from local_rag.design.schema import default_platform_design
    from local_rag.org.storage import ensure_org_vector_store

    ensure_org_vector_store(oid)
    try:
        load_platform_design(org_id=oid, create_if_missing=False)
    except FileNotFoundError:
        save_platform_design(default_platform_design(record.display_name), org_id=oid)
    log.info("[workspace] Org created org_id=%s", oid)
    return manifest, record, root


def delete_organization(
    org_id: str,
    *,
    hard_projects: bool = False,
) -> list[str]:
    from local_rag.workspace.operations import delete_node

    manifest = load_workspace()
    if manifest.organization_by_id(org_id) is None:
        raise ValueError(f"Organization not found: {org_id}")
    root = manifest.org_root(org_id)
    removed_projects: list[str] = []
    if root is not None:
        # delete_node forbids removing the organization root; delete children first.
        for child in manifest.children_of(root.id):
            removed_projects.extend(
                delete_node(child.id, cascade=True, hard_project=hard_projects),
            )
        manifest = load_workspace()
        stray = [
            n for n in manifest.nodes
            if n.org_id == org_id and n.type != NODE_ORGANIZATION
        ]
        for node in stray:
            removed_projects.extend(
                delete_node(node.id, cascade=True, hard_project=hard_projects),
            )
        manifest = load_workspace()
    manifest.organizations = [o for o in manifest.organizations if o.id != org_id]
    if root is not None:
        manifest.nodes = [n for n in manifest.nodes if n.id != root.id]
    manifest._sync_legacy_organization()
    if not manifest.organizations:
        manifest.organization = {}
    issues = validate_workspace(manifest)
    if any(i.severity == "block" for i in issues):
        raise ValueError(issues[0].message)
    save_workspace(manifest)
    from local_rag.vectorstore.chroma_client import purge_org_chroma

    purge_org_chroma(org_id)
    from local_rag.org.storage import remove_org_workspace

    remove_org_workspace(org_id)
    log.info("[workspace] Org deleted org_id=%s hard_projects=%s", org_id, hard_projects)
    return removed_projects


def update_organization_record(
    org_id: str,
    *,
    display_name: str | None = None,
    storage_profile: str | None = None,
) -> OrganizationRecord:
    manifest = load_workspace()
    record = manifest.organization_by_id(org_id)
    if record is None:
        raise ValueError(f"Organization not found: {org_id}")
    if display_name is not None:
        record.display_name = display_name.strip()
        root = manifest.org_root(org_id)
        if root is not None:
            root.display_name = record.display_name
    if storage_profile is not None:
        record.storage_profile = storage_profile.strip()
    manifest._sync_legacy_organization()
    save_workspace(manifest)
    return record


def ensure_node_org_id(node: StructureNode, manifest: WorkspaceManifest) -> str:
    if node.org_id:
        return node.org_id
    if node.parent_id:
        parent = manifest.node_by_id(node.parent_id)
        if parent is not None and parent.org_id:
            node.org_id = parent.org_id
            return node.org_id
    resolved = node_org_id(node, manifest)
    if resolved:
        node.org_id = resolved
        return resolved
    primary = manifest.primary_organization()
    if primary is not None:
        node.org_id = primary.id
        return primary.id
    raise ValueError("Cannot resolve org_id for node")


def organizations_payload(manifest: WorkspaceManifest) -> list[dict[str, Any]]:
    return [o.to_dict() for o in manifest.organizations]


def assert_scope_in_org(scope_node_id: str, org_id: str | None) -> None:
    """Raise ``OrgIsolationError`` when scope node is missing or outside the organization."""
    from local_rag.org.isolation import OrgIsolationError, assert_node_in_org

    assert_node_in_org(scope_node_id, org_id)
