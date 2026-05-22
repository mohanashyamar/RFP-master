"""Scoped structure search across multiple collection projects."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from local_rag import vectorstore
from local_rag.index.types import SearchResult
from local_rag.project.loader import load_manifest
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


def _search_one_project(
    project_id: str,
    query: str,
    max_results: int,
    where: dict[str, Any] | None,
) -> tuple[str, RetrievalOutcome]:
    manifest = load_manifest(project_id)
    if manifest is None:
        empty_meta = RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False)
        return project_id, RetrievalOutcome(
            status="retrieval_error",
            message=f"Missing manifest for {project_id}",
            results=[],
            metadata=empty_meta,
        )
    snap = RuntimeSnapshot.from_manifest(manifest)
    with request_manifest_context(manifest), runtime_snapshot_context(snap):
        vectorstore.load()
        if not vectorstore.is_ready():
            empty_meta = RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False)
            return project_id, RetrievalOutcome(
                status="empty_kb",
                message="Vector store not ready",
                results=[],
                metadata=empty_meta,
            )
        from local_rag.core.context import RAGContext
        man_dict = manifest.to_dict() if hasattr(manifest, "to_dict") else manifest
        scoped_ctx = RAGContext.for_snapshot(snap, man_dict)
        outcome = execute_retrieval(
            query=query,
            max_results=max_results,
            where=where,
            ctx=scoped_ctx,
        )
        return project_id, outcome


def _aggregate_scoped_status(outcomes: list[tuple[str, RetrievalOutcome]]) -> tuple[str, str]:
    ok = sum(1 for _, outcome in outcomes if outcome.status == "ok")
    empty = sum(1 for _, outcome in outcomes if outcome.status == "empty_kb")
    failed = len(outcomes) - ok - empty
    if ok > 0:
        return "ok", f"Matched in {ok} of {len(outcomes)} collection(s)."
    if empty == len(outcomes):
        return "empty_kb", "All scoped collections are empty."
    if failed == len(outcomes):
        last = outcomes[-1][1].message if outcomes else "Scoped search failed."
        return "retrieval_error", last or "Scoped search failed."
    return "no_match", "No relevant content found in scoped collections."


def _collect_project_outcomes(
    project_ids: list[str],
    query: str,
    per_cap: int,
    where: dict[str, Any] | None,
    workers: int,
) -> list[tuple[str, RetrievalOutcome]]:
    if workers == 1:
        return [
            _search_one_project(pid, query, per_cap, where)
            for pid in project_ids
        ]
    outcomes: list[tuple[str, RetrievalOutcome]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_search_one_project, pid, query, per_cap, where): pid
            for pid in project_ids
        }
        for future in as_completed(futures):
            outcomes.append(future.result())
    return outcomes


def _merge_search_hits(
    outcomes: list[tuple[str, RetrievalOutcome]],
) -> tuple[list[ScopedSearchHit], int, int]:
    merged: list[ScopedSearchHit] = []
    ok_count = 0
    empty_count = 0
    for project_id, outcome in outcomes:
        if outcome.status == "ok":
            ok_count += 1
            for hit in outcome.results:
                merged.append(ScopedSearchHit(project_id=project_id, result=hit))
        elif outcome.status == "empty_kb":
            empty_count += 1
    return merged, ok_count, empty_count


def execute_scoped_search(
    project_ids: list[str],
    *,
    query: str,
    max_results: int,
    where: dict[str, Any] | None = None,
    max_workers: int = 4,
    per_project_max: int | None = None,
) -> ScopedSearchOutcome:
    """Search multiple projects; ``max_results`` caps merged hits globally."""
    if not project_ids:
        return ScopedSearchOutcome(
            status="no_match",
            message="No collections in scope",
            hits=[],
            project_ids=[],
            summary=ScopedSearchSummary(0, 0, 0, 0),
        )
    per_cap = per_project_max if per_project_max is not None else max_results
    workers = min(max(1, max_workers), len(project_ids))
    outcomes = _collect_project_outcomes(project_ids, query, per_cap, where, workers)
    merged, ok_count, empty_count = _merge_search_hits(outcomes)
    merged.sort(
        key=lambda item: item.result.rerank_score or item.result.vector_score or 0.0,
        reverse=True,
    )
    display = merged[:max(1, max_results)]
    status, message = _aggregate_scoped_status(outcomes)
    if not display and status == "ok":
        status = "no_match"
        message = "No relevant content found in scoped collections."
    summary = ScopedSearchSummary(
        projects_searched=len(project_ids),
        projects_ok=ok_count,
        projects_empty=empty_count,
        projects_failed=len(project_ids) - ok_count - empty_count,
    )
    return ScopedSearchOutcome(
        status=status,
        message=message,
        hits=display,
        project_ids=project_ids,
        summary=summary,
    )
