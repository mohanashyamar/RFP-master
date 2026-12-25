"""Multi-organization workspace helpers."""

from __future__ import annotations

from typing import Any

from local_rag.workspace.loader import load_workspace, save_workspace
from local_rag.logger import log
from local_rag.workspace.migrate import DEFAULT_STRUCTURE_SCHEMA
from local_rag.workspace.schema import (
    NODE_ORGANIZATION,
    STORAGE_PROFILES,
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


def _validate_org_fields(*, display_name: str | None = None, storage_profile: str | None = None) -> None:
    if display_name is not None and not display_name.strip():
        raise ValueError("Organization display_name must not be empty.")
    if storage_profile is not None:
        cleaned = storage_profile.strip()
        if cleaned not in STORAGE_PROFILES:
            raise ValueError(f"Unknown storage profile: {cleaned!r}")


def rollback_created_organization(
    org_id: str,
    *,
    remove_workspace: bool = True,
    remove_db_row: bool = True,
    remove_disk: bool = True,
) -> None:
    """Best-effort cleanup of partially created organization state owned by this caller."""
    from local_rag.db.postgres import is_postgres_store_enabled
    from local_rag.org.storage import remove_org_workspace

    if remove_workspace:
        try:
            manifest = load_workspace(create_if_missing=False)
            had_org = manifest.organization_by_id(org_id) is not None
            had_nodes = any(n.org_id == org_id for n in manifest.nodes)
            if had_org or had_nodes:
                manifest.organizations = [o for o in manifest.organizations if o.id != org_id]
                manifest.nodes = [n for n in manifest.nodes if n.org_id != org_id]
                manifest._sync_legacy_organization()
                if not manifest.organizations:
                    manifest.organization = {}
                save_workspace(manifest)
        except FileNotFoundError:
            pass
        except Exception as exc:
            log.warning("[workspace] Rollback workspace cleanup failed org_id=%s: %s", org_id, exc)

    if remove_db_row and is_postgres_store_enabled():
        try:
            from local_rag.db.organization_store import delete_organization_row

            delete_organization_row(org_id)
        except Exception as exc:
            log.warning("[workspace] Rollback Postgres org cleanup failed org_id=%s: %s", org_id, exc)

    if remove_disk:
        try:
            remove_org_workspace(org_id)
        except Exception as exc:
            log.warning("[workspace] Rollback disk cleanup failed org_id=%s: %s", org_id, exc)
    log.info(
        "[workspace] Rolled back organization org_id=%s workspace=%s db=%s disk=%s",
        org_id,
        remove_workspace,
        remove_db_row,
        remove_disk,
    )


def create_organization(
    *,
    display_name: str,
    storage_profile: str = "local",
    org_id: str | None = None,
) -> tuple[WorkspaceManifest, OrganizationRecord, StructureNode]:
    from local_rag.org.storage import validate_org_id_segment

    _validate_org_fields(display_name=display_name, storage_profile=storage_profile)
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
    oid = (org_id.strip() if org_id is not None else None) or _unique_org_id(display_name, manifest)
    validate_org_id_segment(oid)
    if manifest.organization_by_id(oid) is not None:
        raise ValueError(f"Organization already exists: {oid}")
    record = OrganizationRecord(
        id=oid,
        display_name=display_name.strip(),
        storage_profile=storage_profile.strip(),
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

    claimed_db_row = False
    saved_workspace = False
    created_disk = False
    if is_postgres_store_enabled():
        from local_rag.db.organization_store import claim_new_organization

        # Atomically claim org_id so a concurrent duplicate slug never rolls back the winner.
        if not claim_new_organization(oid, record.display_name):
            raise ValueError(f"Organization already exists: {oid}")
        claimed_db_row = True

    try:
        save_workspace(manifest)
        saved_workspace = True
        from local_rag.design.loader import load_platform_design, save_platform_design
        from local_rag.design.schema import default_platform_design
        from local_rag.org.storage import ensure_org_vector_store

        ensure_org_vector_store(oid)
        created_disk = True
        try:
            load_platform_design(org_id=oid, create_if_missing=False)
        except FileNotFoundError:
            save_platform_design(default_platform_design(record.display_name), org_id=oid)
    except Exception:
        if saved_workspace or claimed_db_row or created_disk:
            rollback_created_organization(
                oid,
                remove_workspace=saved_workspace,
                remove_db_row=claimed_db_row,
                remove_disk=created_disk,
            )
        raise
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
    from local_rag.org.cleanup import purge_org_data_for_deletion

    cleanup = purge_org_data_for_deletion(
        org_id,
        project_ids=removed_projects,
        revoke_keys=True,
        remove_uploads=True,
    )
    from local_rag.db.postgres import is_postgres_store_enabled

    if is_postgres_store_enabled():
        from local_rag.db.organization_store import delete_organization_row

        delete_organization_row(org_id)
    if cleanup.errors:
        log.error(
            "[workspace] Org deletion completed with partial cleanup errors org_id=%s errors=%s",
            org_id,
            cleanup.errors,
        )
        _record_cleanup_reconciliation(org_id, removed_projects, list(cleanup.errors))
    log.info("[workspace] Org deleted org_id=%s hard_projects=%s", org_id, hard_projects)
    return removed_projects


def _record_cleanup_reconciliation(
    org_id: str,
    project_ids: list[str],
    errors: list[str],
) -> None:
    """Append a structured reconciliation entry when org deletion had partial cleanup errors."""
    import json
    from datetime import datetime, timezone
    from local_rag.runtime_config.paths import active_project_root

    try:
        log_dir = active_project_root() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / "cleanup_reconciliation.jsonl"
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "org_id": org_id,
            "project_ids": project_ids,
            "errors": errors,
        }
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
    except Exception as exc:
        log.warning("[workspace] Failed to write cleanup reconciliation log: %s", exc)


def delete_organization_with_report(
    org_id: str,
    *,
    hard_projects: bool = False,
) -> tuple[list[str], list[str]]:
    """Delete an organization and return (removed_project_ids, cleanup_errors)."""
    from local_rag.org.cleanup import OrgCleanupReport
    import local_rag.org.cleanup as cleanup_mod

    captured_errors: list[str] = []
    orig_purge = cleanup_mod.purge_org_data_for_deletion

    def _wrapped_purge(*args, **kwargs) -> OrgCleanupReport:
        report = orig_purge(*args, **kwargs)
        captured_errors.extend(report.errors)
        return report

    cleanup_mod.purge_org_data_for_deletion = _wrapped_purge  # type: ignore[assignment]
    try:
        removed = delete_organization(org_id, hard_projects=hard_projects)
    finally:
        cleanup_mod.purge_org_data_for_deletion = orig_purge  # type: ignore[assignment]
    return removed, captured_errors


def update_organization_record(
    org_id: str,
    *,
    display_name: str | None = None,
    storage_profile: str | None = None,
) -> OrganizationRecord:
    _validate_org_fields(display_name=display_name, storage_profile=storage_profile)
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
    """Raise OrgIsolationError when scope node is missing or outside the organization."""
    from local_rag.org.isolation import assert_node_in_org

    assert_node_in_org(scope_node_id, org_id)
