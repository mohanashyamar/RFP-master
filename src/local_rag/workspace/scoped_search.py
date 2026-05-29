"""Scoped structure search across collections in one organization vector store."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag import vectorstore
from local_rag.core.context import RAGContext
from local_rag.index.types import SearchResult
from local_rag.org.isolation import OrgIsolationError, filter_project_ids_for_org
from local_rag.org.storage import org_index_block, resolve_project_org_context
from local_rag.project.loader import load_manifest
from local_rag.project.manifest import ProjectManifest
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome, execute_retrieval
from local_rag.runtime_config.snapshot import RuntimeSnapshot, runtime_snapshot_context
from local_rag.runtime_config.state import request_manifest_context


@dataclass
class ScopedSearchHit:
    project_id: str
    result: SearchResult


@dataclass
class ScopedSearchSummary:
    projects_searched: int
    projects_ok: int
    projects_empty: int
    projects_failed: int


@dataclass
class ScopedSearchOutcome:
    status: str
    message: str
    hits: list[ScopedSearchHit]
    project_ids: list[str]
    summary: ScopedSearchSummary | None = None
    retrieval_meta: RetrievalMetadata | None = None


def _org_id_for_project_ids(project_ids: list[str]) -> str:
    org_ids: set[str] = set()
    for pid in project_ids:
        oid, _ = resolve_project_org_context(pid)
        if oid:
            org_ids.add(oid)
    if len(org_ids) > 1:
        raise OrgIsolationError("Scoped search spans multiple organizations.")
    if not org_ids:
        return ""
    return next(iter(org_ids))


def _manifest_for_org_search(org_id: str, project_ids: list[str]) -> ProjectManifest | None:
    for pid in project_ids:
        manifest = load_manifest(pid)
        if manifest is not None:
            index = dict(manifest.index or {})
            index.update(org_index_block(org_id))
            manifest.index = index
            return manifest
    return None


def _snapshot_for_org_search(manifest: ProjectManifest, org_id: str) -> RuntimeSnapshot:
    index = dict(manifest.index or {})
    index.update(org_index_block(org_id))
    manifest.index = index
    return RuntimeSnapshot.from_manifest(manifest)


def execute_scoped_search(
    project_ids: list[str],
    *,
    query: str,
    max_results: int,
    where: dict[str, Any] | None = None,
    scope_node_id: str | None = None,
    max_workers: int = 4,
    per_project_max: int | None = None,
) -> ScopedSearchOutcome:
    """Search collections via one org vector store and one combined metadata filter."""
    _ = max_workers
    _ = per_project_max
    if scope_node_id:
        from local_rag.workspace.loader import load_workspace
        from local_rag.workspace.operations import collection_project_ids_for_scope

        if load_workspace().node_by_id(scope_node_id) is None:
            return ScopedSearchOutcome(
                status="scope_not_found",
                message=f"Scope node not found: {scope_node_id}",
                hits=[],
                project_ids=[],
                summary=ScopedSearchSummary(0, 0, 0, 0),
            )
        if not project_ids:
            project_ids = collection_project_ids_for_scope(scope_node_id)
    if not project_ids:
        return ScopedSearchOutcome(
            status="empty_scope",
            message="No collections in scope",
            hits=[],
            project_ids=[],
            summary=ScopedSearchSummary(0, 0, 0, 0),
        )
    org_id = _org_id_for_project_ids(project_ids)
    if not org_id:
        return ScopedSearchOutcome(
            status="empty_scope",
            message="No collections in scope for an organization.",
            hits=[],
            project_ids=[],
            summary=ScopedSearchSummary(0, 0, 0, 0),
        )
    from local_rag.org_registry import get_org_registry

    if org_id and get_org_registry().is_org_stopped(org_id):
        return ScopedSearchOutcome(
            status="org_stopped",
            message=(
                f"Organization {org_id!r} is stopped. "
                "Start the organization from the dashboard before querying."
            ),
            hits=[],
            project_ids=project_ids,
            summary=ScopedSearchSummary(len(project_ids), 0, 0, len(project_ids)),
        )
    project_ids = filter_project_ids_for_org(project_ids, org_id)
    if not project_ids:
        return ScopedSearchOutcome(
            status="empty_scope",
            message="No collections in scope for the active organization.",
            hits=[],
            project_ids=[],
            summary=ScopedSearchSummary(0, 0, 0, 0),
        )
    manifest = _manifest_for_org_search(org_id, project_ids) if org_id else None
    if manifest is None:
        return ScopedSearchOutcome(
            status="retrieval_error",
            message="No manifest found for scoped collections.",
            hits=[],
            project_ids=project_ids,
            summary=ScopedSearchSummary(len(project_ids), 0, 0, len(project_ids)),
        )
    from local_rag.index.chroma_filters import build_chroma_where

    scoped_where = build_chroma_where(org_id=org_id, project_ids=project_ids)
    if where and scoped_where:
        combined_where = {"$and": [where, scoped_where]}
    elif scoped_where:
        combined_where = scoped_where
    else:
        combined_where = where
    snapshot = _snapshot_for_org_search(manifest, org_id)
    manifest_dict = manifest.to_dict() if hasattr(manifest, "to_dict") else manifest
    with request_manifest_context(manifest), runtime_snapshot_context(snapshot):
        vectorstore.sync_vectorstore_if_kb_rebuilt_externally()
        vectorstore.load()
        if not vectorstore.is_ready():
            return ScopedSearchOutcome(
                status="kb_not_ready",
                message="Knowledge base is not ready for scoped search.",
                hits=[],
                project_ids=project_ids,
                summary=ScopedSearchSummary(len(project_ids), 0, 0, len(project_ids)),
            )
        if vectorstore.status().chunk_count == 0:
            return ScopedSearchOutcome(
                status="empty_kb",
                message="All scoped collections are empty.",
                hits=[],
                project_ids=project_ids,
                summary=ScopedSearchSummary(len(project_ids), 0, len(project_ids), 0),
            )
        rag_ctx = RAGContext.for_snapshot(snapshot, manifest_dict)
        outcome = execute_retrieval(
            query=query,
            max_results=max_results,
            where=combined_where,
            ctx=rag_ctx,
        )
    fallback_pid = project_ids[0] if len(project_ids) == 1 else ""
    merged: list[ScopedSearchHit] = []
    if outcome.status in {"ok", "no_match"}:
        for hit in outcome.results:
            pid = (hit.project_id or "").strip() or fallback_pid
            merged.append(ScopedSearchHit(project_id=pid, result=hit))
    summary = ScopedSearchSummary(
        projects_searched=len(project_ids),
        projects_ok=1 if outcome.status == "ok" and merged else 0,
        projects_empty=1 if outcome.status == "empty_kb" else 0,
        projects_failed=0 if outcome.status in {"ok", "empty_kb", "no_match"} else 1,
    )
    status = outcome.status
    message = outcome.message
    if not merged and status == "ok":
        status = "no_match"
        message = "No relevant content found in scoped collections."
    return ScopedSearchOutcome(
        status=status,
        message=message,
        hits=merged[:max(1, max_results)],
        project_ids=project_ids,
        summary=summary,
        retrieval_meta=outcome.metadata,
    )
