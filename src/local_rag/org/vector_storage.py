"""Org-unified vs legacy per-project vector storage detection and reporting."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from local_rag.org.storage import (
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
    legacy_exists = legacy_project_vector_path(project_id).is_dir()
    if not effective_org:
        return VectorStorageReport(
            org_id=None,
            project_id=project_id,
            mode="unlinked",
            resolved_path="",
            collection="",
            legacy_path_exists=legacy_exists,
            org_path_exists=False,
            recommendation="link collection under an organization in the workspace",
        )
    block = resolve_vector_index_for_project(project_id, index)
    path_str = str(block.get("path", ""))
    collection = str(block.get("collection", ""))
    org_exists = org_vector_db_path(effective_org).is_dir()
    mode = "per_project"
    recommendation = "ok"
    bm25 = str(block.get("bm25_path", ""))
    if bm25:
        recommendation = f"per-project collection {collection}; BM25 at {bm25}"
    if legacy_exists:
        recommendation = (
            f"orphan legacy path projects/{project_id}/vector_db exists; "
            "remove the orphan directory or re-ingest under the organization"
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
    """Warn when orphan per-project vector_db directories exist on disk."""
    warnings: list[str] = []
    for report in org_storage_consistency(org_id):
        if report.legacy_path_exists and report.recommendation != "ok":
            warnings.append(
                f"Collection {report.project_id!r}: {report.recommendation}",
            )
    return warnings
