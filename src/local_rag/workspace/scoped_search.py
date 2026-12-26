"""Scoped structure search across collections in one organization."""

from __future__ import annotations

import contextvars

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from local_rag import vectorstore
from local_rag.core.context import RAGContext
from local_rag.index.types import SearchResult
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError, filter_project_ids_for_org
from local_rag.org.storage import resolve_project_org_context
from local_rag.project.loader import load_manifest
from local_rag.retrieval import RetrievalMetadata, execute_retrieval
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
        raise OrgIsolationError(
            "No collections in scope resolve to an organization. "
            "Link collections in the workspace before searching.",
        )
    return next(iter(org_ids))


def _narrow_where_for_project(
    where: dict[str, Any] | None,
    project_id: str,
) -> dict[str, Any]:
    """Ensure a worker searching one project cannot return chunks from sibling projects."""
    scoped_clause: dict[str, Any] = {"project_id": {"$eq": project_id}}
    if not where:
        return scoped_clause
    if "$and" in where and isinstance(where.get("$and"), list):
        kept = [
            item
            for item in where["$and"]
            if not (isinstance(item, dict) and set(item.keys()) == {"project_id"})
        ]
        other = {k: v for k, v in where.items() if k not in {"$and", "project_id"}}
        clauses = [*kept, scoped_clause]
        if other:
            clauses.append(other)
        return {"$and": clauses} if len(clauses) > 1 else clauses[0]
    cleaned = {k: v for k, v in where.items() if k != "project_id"}
    if not cleaned:
        return scoped_clause
    return {"$and": [cleaned, scoped_clause]}


def _dedupe_scoped_hits(hits: list[ScopedSearchHit]) -> list[ScopedSearchHit]:
    """Deduplicate merged multi-project hits by chunk_id (or document text), keeping best score."""
    best: dict[str, ScopedSearchHit] = {}
    for hit in hits:
        key = hit.result.chunk_id or f"{hit.project_id}:{hit.result.source}:{hit.result.page}:{hit.result.document}"
        existing = best.get(key)
        if existing is None or (hit.result.rerank_score or 0.0) > (existing.result.rerank_score or 0.0):
            best[key] = hit
    deduped = list(best.values())
    deduped.sort(key=lambda h: h.result.rerank_score, reverse=True)
    return deduped


def _search_one_project(
    project_id: str,
    *,
    query: str,
    per_cap: int,
    where: dict[str, Any] | None,
    query_variants: list[str] | None = None,
    include_low_confidence: bool = False,
) -> tuple[str, list[ScopedSearchHit], str]:
    manifest = load_manifest(project_id)
    if manifest is None:
        return project_id, [], "no_manifest"
    org_id, _node_id = resolve_project_org_context(project_id)
    if org_id:
        from local_rag.org.runtime import manifest_with_resolved_index

        manifest = manifest_with_resolved_index(manifest, org_id)
    snapshot = RuntimeSnapshot.from_manifest(manifest)
    manifest_dict = manifest.to_dict() if hasattr(manifest, "to_dict") else manifest
    try:
        with request_manifest_context(manifest), runtime_snapshot_context(snapshot):
            vectorstore.sync_vectorstore_if_kb_rebuilt_externally()
            vectorstore.load()
            if not vectorstore.is_ready():
                return project_id, [], "not_ready"
            if vectorstore.status().chunk_count == 0:
                return project_id, [], "empty"
            rag_ctx = RAGContext.for_snapshot(snapshot, manifest_dict)
            project_where = _narrow_where_for_project(where, project_id)
            outcome = execute_retrieval(
                query=query,
                max_results=per_cap,
                where=project_where,
                query_variants=query_variants,
                ctx=rag_ctx,
            )
            from local_rag.retrieval.http_audit import audit_retrieval_outcome

            audit_retrieval_outcome(
                tool="scoped_search",
                query=query,
                outcome=outcome,
                extra={"project_id": project_id},
            )
            if outcome.status != "ok":
                if outcome.status == "no_match":
                    low_hits = (
                        [
                            ScopedSearchHit(project_id=str(hit.project_id or project_id), result=hit)
                            for hit in outcome.results
                        ]
                        if include_low_confidence and outcome.results
                        else []
                    )
                    return project_id, low_hits, "no_match"
                return project_id, [], outcome.status
            hits = [
                ScopedSearchHit(project_id=str(hit.project_id or project_id), result=hit)
                for hit in outcome.results
            ]
            return project_id, hits, "ok" if hits else "no_match"
    except Exception as exc:
        log.warning("[scoped_search] project %r failed: %s", project_id, exc)
        return project_id, [], "error"


def _execute_scoped_search_fanout(
    project_ids: list[str],
    *,
    query: str,
    max_results: int,
    where: dict[str, Any] | None,
    max_workers: int,
    per_project_max: int | None,
    query_variants: list[str] | None = None,
    include_low_confidence: bool = False,
) -> ScopedSearchOutcome:
    per_cap = per_project_max if per_project_max is not None else max(max_results, 1)
    all_hits: list[ScopedSearchHit] = []
    low_confidence_hits: list[ScopedSearchHit] = []
    summary = ScopedSearchSummary(
        projects_searched=len(project_ids),
        projects_ok=0,
        projects_empty=0,
        projects_failed=0,
    )
    workers = min(max(1, max_workers), len(project_ids))
    if workers <= 1:
        iterators = (
            _search_one_project(
                pid,
                query=query,
                per_cap=per_cap,
                where=where,
                query_variants=query_variants,
                include_low_confidence=include_low_confidence,
            )
            for pid in project_ids
        )
        results = list(iterators)
    else:
        results = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {}
            for pid in project_ids:
                ctx = contextvars.copy_context()
                futures[
                    pool.submit(
                        ctx.run,
                        _search_one_project,
                        pid,
                        query=query,
                        per_cap=per_cap,
                        where=where,
                        query_variants=query_variants,
                        include_low_confidence=include_low_confidence,
                    )
                ] = pid
            for future in as_completed(futures):
                results.append(future.result())
    for _pid, hits, status in results:
        if status == "ok":
            summary.projects_ok += 1
            all_hits.extend(hits)
        elif status in {"empty", "no_match"}:
            summary.projects_empty += 1
            if include_low_confidence and hits:
                low_confidence_hits.extend(hits)
        else:
            summary.projects_failed += 1
    top_hits = _dedupe_scoped_hits(all_hits)[:max(1, max_results)]
    if top_hits:
        return ScopedSearchOutcome(
            status="ok",
            message="",
            hits=top_hits,
            project_ids=project_ids,
            summary=summary,
        )
    if summary.projects_failed == len(project_ids):
        return ScopedSearchOutcome(
            status="retrieval_error",
            message="Scoped search failed for all collections.",
            hits=[],
            project_ids=project_ids,
            summary=summary,
        )
    fallback_hits = (
        _dedupe_scoped_hits(low_confidence_hits)[:max(1, max_results)]
        if include_low_confidence and low_confidence_hits
        else []
    )
    return ScopedSearchOutcome(
        status="no_match",
        message="No relevant content found in scoped collections.",
        hits=fallback_hits,
        project_ids=project_ids,
        summary=summary,
    )


def execute_scoped_search(
    project_ids: list[str],
    *,
    query: str,
    max_results: int,
    where: dict[str, Any] | None = None,
    scope_node_id: str | None = None,
    max_workers: int = 4,
    per_project_max: int | None = None,
    query_variants: list[str] | None = None,
    include_low_confidence: bool = False,
) -> ScopedSearchOutcome:
    """Search collections within one organization."""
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
    try:
        org_id = _org_id_for_project_ids(project_ids)
    except OrgIsolationError as exc:
        return ScopedSearchOutcome(
            status="isolation_error",
            message=str(exc),
            hits=[],
            project_ids=project_ids,
            summary=ScopedSearchSummary(len(project_ids), 0, 0, len(project_ids)),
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
    from local_rag.workspace.access import filter_projects_with_read_access

    project_ids = filter_projects_with_read_access(project_ids)
    if not project_ids:
        return ScopedSearchOutcome(
            status="empty_scope",
            message="No authorized collections in scope for this caller.",
            hits=[],
            project_ids=[],
            summary=ScopedSearchSummary(0, 0, 0, 0),
        )
    return _execute_scoped_search_fanout(
        project_ids,
        query=query,
        max_results=max_results,
        where=where,
        max_workers=max_workers,
        per_project_max=per_project_max,
        query_variants=query_variants,
        include_low_confidence=include_low_confidence,
    )
