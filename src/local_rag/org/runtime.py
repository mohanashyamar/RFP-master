"""Organization-level runtime snapshot and vectorstore warm-up."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.org.storage import org_index_block, resolve_project_org_context
from local_rag.project.loader import load_manifest
from local_rag.project.manifest import ProjectManifest
from local_rag.runtime_config.snapshot import RuntimeSnapshot


@dataclass(frozen=True)
class OrgWarmState:
    org_id: str
    snapshot: RuntimeSnapshot
    reference_project_id: str
    project_ids: tuple[str, ...]


def manifest_with_org_index(manifest: ProjectManifest, org_id: str) -> ProjectManifest:
    """Return a copy of ``manifest`` with the org-unified index block applied."""
    data = manifest.to_dict()
    data["index"] = org_index_block(org_id, provider=str((manifest.index or {}).get("backend", "chroma")))
    return ProjectManifest.from_dict(data)


def build_org_snapshot(org_id: str, project_ids: list[str]) -> tuple[RuntimeSnapshot, ProjectManifest]:
    """Build a runtime snapshot that targets the org vector store."""
    if not project_ids:
        raise KeyError(f"No collections for organization: {org_id}")
    reference_id = project_ids[0]
    base = load_manifest(reference_id)
    if base is None:
        raise KeyError(f"Reference project not found: {reference_id}")
    scoped = manifest_with_org_index(base, org_id)
    return RuntimeSnapshot.from_manifest(scoped), scoped


def org_uses_unified_store(org_id: str, project_ids: list[str]) -> bool:
    """True when collections should share the org vector path (greenfield or migrated)."""
    from local_rag.org.storage import org_vector_db_path

    if org_vector_db_path(org_id).is_dir():
        return True
    for pid in project_ids:
        manifest = load_manifest(pid)
        if manifest is None:
            continue
        path = str((manifest.index or {}).get("path", ""))
        if "_workspace/orgs/" in path or "{org_id}" in path:
            return True
        resolved_oid, _ = resolve_project_org_context(pid)
        if resolved_oid == org_id:
            return True
    return False
