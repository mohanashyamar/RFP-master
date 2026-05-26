"""Org-unified vs legacy per-project vector storage detection and reporting."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from local_rag.org.storage import (
    LEGACY_VECTOR_PATH_TEMPLATE,
    org_vector_db_path,
    resolve_project_org_context,
    resolve_vector_index_for_project,
)
from local_rag.project.loader import load_manifest, projects_root
from local_rag.workspace.org import project_ids_for_org


@dataclass(frozen=True)
class VectorStorageReport:
    org_id: str | None
    project_id: str | None
    mode: str
    resolved_path: str
    collection: str
    legacy_path_exists: bool
    org_path_exists: bool
    recommendation: str

    def to_dict(self) -> dict[str, str | bool]:
        return {
            "org_id": self.org_id or "",
            "project_id": self.project_id or "",
            "mode": self.mode,
            "resolved_path": self.resolved_path,
            "collection": self.collection,
            "legacy_path_exists": self.legacy_path_exists,
            "org_path_exists": self.org_path_exists,
            "recommendation": self.recommendation,
        }


def legacy_project_vector_path(project_id: str) -> Path:
    return projects_root() / project_id / "vector_db"


def vector_storage_report(
    project_id: str,
    *,
    org_id: str | None = None,
) -> VectorStorageReport:
    """Describe which vector store path ingest/retrieval will use for ``project_id``."""
    resolved_org, _node = resolve_project_org_context(project_id)
    effective_org = org_id or resolved_org
    manifest = load_manifest(project_id)
    index = manifest.index if manifest is not None else {}
    block = resolve_vector_index_for_project(project_id, index)
    path_str = str(block.get("path", ""))
    collection = str(block.get("collection", ""))
    uses_org = bool(effective_org) and (
        "_workspace/orgs/" in path_str
        or "{org_id}" in path_str
        or (effective_org and org_vector_db_path(effective_org).is_dir())
    )
    legacy_exists = legacy_project_vector_path(project_id).is_dir()
    org_exists = bool(effective_org) and org_vector_db_path(effective_org).is_dir()
    if uses_org:
        mode = "org_unified"
        recommendation = "ok"
        if legacy_exists and not org_exists:
            recommendation = "run: local-rag workspace migrate-org " + effective_org
        elif legacy_exists and org_exists:
            recommendation = "legacy data may remain; migrate-org is idempotent"
    else:
        mode = "legacy_per_project"
        recommendation = "link collection under an org and run workspace migrate-org"
        if effective_org:
            recommendation = (
                f"org {effective_org!r} linked but index still legacy; "
                "compile/apply library design or migrate-org"
            )
    return VectorStorageReport(
        org_id=effective_org,
        project_id=project_id,
        mode=mode,
        resolved_path=path_str,
        collection=collection,
        legacy_path_exists=legacy_exists,
        org_path_exists=org_exists,
        recommendation=recommendation,
    )


def org_storage_consistency(org_id: str) -> list[VectorStorageReport]:
    """Report storage mode for every collection in an organization."""
    return [vector_storage_report(pid, org_id=org_id) for pid in project_ids_for_org(org_id)]


def warn_mixed_org_storage(org_id: str) -> list[str]:
    """Return human-readable warnings when an org mixes legacy and unified paths."""
    reports = org_storage_consistency(org_id)
    modes = {r.mode for r in reports}
    warnings: list[str] = []
    if len(modes) > 1:
        warnings.append(
            f"Organization {org_id!r} mixes storage modes: {sorted(modes)}. "
            "Run workspace migrate-org for each legacy collection.",
        )
    for report in reports:
        if report.mode == "legacy_per_project" and report.org_id:
            warnings.append(
                f"Collection {report.project_id!r} uses legacy path; {report.recommendation}",
            )
    return warnings
