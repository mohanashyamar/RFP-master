"""Migrate workspace.yaml from v2 (single org) to v3 (multi-org)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from local_rag.workspace.loader import workspace_path
from local_rag.workspace.schema import (
    STRUCTURE_SCHEMA_VERSION,
    NODE_ORGANIZATION,
    OrganizationRecord,
    StructureNode,
    WorkspaceManifest,
    slugify_org_id,
)


DEFAULT_ORG_ID = "default"


def _infer_org_id_from_legacy(manifest: WorkspaceManifest) -> str:
    name = str(manifest.organization.get("display_name") or "Organization")
    candidate = slugify_org_id(name)
    return candidate or DEFAULT_ORG_ID


def _assign_org_ids_from_roots(manifest: WorkspaceManifest, org_id: str) -> None:
    roots = [n for n in manifest.nodes if n.parent_id is None]
    if not roots:
        return
    root = roots[0]
    if root.org_id and root.org_id != org_id:
        org_id = root.org_id
    root.org_id = org_id
    by_parent: dict[str | None, list[StructureNode]] = {}
    for node in manifest.nodes:
        by_parent.setdefault(node.parent_id, []).append(node)
    stack = [root.id]
    while stack:
        current_id = stack.pop()
        current = manifest.node_by_id(current_id)
        if current is None:
            continue
        for child in by_parent.get(current_id, []):
            child.org_id = org_id
            stack.append(child.id)


def migrate_manifest_to_v3(manifest: WorkspaceManifest) -> WorkspaceManifest:
    """Return a v3 manifest; idempotent when already v3."""
    if manifest.schema_version >= STRUCTURE_SCHEMA_VERSION and manifest.organizations:
        for node in manifest.nodes:
            if node.org_id is None and node.parent_id is None and node.type == NODE_ORGANIZATION:
                node.org_id = manifest.organizations[0].id
        return manifest
    org_id = _infer_org_id_from_legacy(manifest)
    org_record = OrganizationRecord(
        id=org_id,
        display_name=str(manifest.organization.get("display_name") or "Organization"),
        storage_profile=str(manifest.organization.get("storage_profile") or "local"),
    )
    _assign_org_ids_from_roots(manifest, org_id)
    for node in manifest.nodes:
        if node.org_id is None:
            node.org_id = org_id
    manifest.organizations = [org_record]
    manifest.schema_version = STRUCTURE_SCHEMA_VERSION
    return manifest


def migrate_workspace_file(*, backup: bool = True) -> dict[str, Any]:
    """Load workspace.yaml, migrate to v3, save. Returns summary dict."""
    path = workspace_path()
    if not path.is_file():
        return {"migrated": False, "reason": "no workspace file"}
    if backup:
        bak = path.with_suffix(".yaml.bak")
        shutil.copy2(path, bak)
    import yaml
    from local_rag.project.io import dumps_manifest

    data = yaml.safe_load(path.read_text(encoding="utf-8").strip()) or {}
    manifest = WorkspaceManifest.from_dict(data if isinstance(data, dict) else {})
    before_version = manifest.schema_version
    manifest = migrate_manifest_to_v3(manifest)
    path.write_text(dumps_manifest(manifest.to_dict()), encoding="utf-8")
    return {
        "migrated": before_version < STRUCTURE_SCHEMA_VERSION or not manifest.organizations,
        "schema_version": manifest.schema_version,
        "organizations": [o.id for o in manifest.organizations],
        "node_count": len(manifest.nodes),
    }
