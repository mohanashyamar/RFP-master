"""Organization-level runtime snapshot helpers."""

from __future__ import annotations

from dataclasses import dataclass

from local_rag.org.storage import project_index_block
from local_rag.project.loader import load_manifest
from local_rag.project.manifest import ProjectManifest
from local_rag.runtime_config.snapshot import RuntimeSnapshot


@dataclass(frozen=True)
class OrgWarmState:
    org_id: str
    snapshot: RuntimeSnapshot
    reference_project_id: str
    project_ids: tuple[str, ...]


def manifest_with_resolved_index(manifest: ProjectManifest, org_id: str) -> ProjectManifest:
    """Return a copy of ``manifest`` with the resolved per-project index block."""
    data = manifest.to_dict()
    index = manifest.index if isinstance(manifest.index, dict) else {}
    provider = str(index.get("backend", "chroma"))
    database_name = index.get("database")
    db_name = str(database_name).strip() if database_name else None
    manifest_coll = index.get("collection")
    coll_override = str(manifest_coll).strip() if manifest_coll else None
    data["index"] = project_index_block(
        org_id,
        manifest.project_id,
        provider=provider,
        database_name=db_name,
        collection_name=coll_override,
    )
    return ProjectManifest.from_dict(data)


def reference_org_snapshot(
    org_id: str,
    project_ids: list[str],
) -> tuple[RuntimeSnapshot, ProjectManifest]:
    """Reference snapshot from the first collection (org warm state metadata only)."""
    if not project_ids:
        raise KeyError(f"No collections for organization: {org_id}")
    reference_id = project_ids[0]
    base = load_manifest(reference_id)
    if base is None:
        raise KeyError(f"Reference project not found: {reference_id}")
    scoped = manifest_with_resolved_index(base, org_id)
    return RuntimeSnapshot.from_manifest(scoped), scoped
