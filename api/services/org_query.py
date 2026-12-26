"""Organization-scoped search and generate across multiple project scopes."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from local_rag.generation.status import (
    RETRIEVAL_NO_LLM_STATUSES,
    no_llm_status_answer,
    resolve_generation_api_status,
)
from local_rag.org.request_scope import (  # re-exported for API routes and MCP
    OrgScopeContext,
    org_request_scope,
    resolve_org_scope,
)

__all__ = [
    "OrgScopeContext",
    "OrgQueryFilters",
    "org_request_scope",
    "resolve_org_scope",
    "build_chroma_where",
    "run_org_search",
    "prepare_org_generate",
    "org_generate_payload",
    "run_org_generate",
    "stream_org_generate_tokens",
]
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError
from local_rag.eval.faithfulness import evaluate_faithfulness
from local_rag.tool_output_sanitize import sanitize_generation_answer
from local_rag.workspace.scoped_generate import (
    ScopedGenerateContext,
    finalize_scoped_answer,
    prepare_scoped_generate,
    stream_scoped_answer,
)
from local_rag.workspace.scoped_search import (
    ScopedSearchHit,
    ScopedSearchOutcome,
    ScopedSearchSummary,
    execute_scoped_search,
)
from api.services.retrieval_metadata import retrieval_metadata_payload


@dataclass(frozen=True)
class OrgQueryFilters:
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None
    filter_sheet_name: str | None = None
    filter_chunk_kind: str | None = None
    filter_group_label: str | None = None
    filter_absent_in: str | None = None
    filter_period: str | None = None
    filter_corpus_tags: dict[str, str] | None = None


def build_chroma_where(
    filters: OrgQueryFilters,
    org_id: str,
    project_ids: list[str],
) -> dict[str, Any] | None:
    from api.services.index_filter_bridge import index_filter_from_request

    return index_filter_from_request(filters, org_id=org_id, project_scope=project_ids)


def _bm25_stale_flag() -> bool:
    from local_rag import vectorstore
    from local_rag.vectorstore import bm25_index_loaded

    chunk_count = vectorstore.status().chunk_count if vectorstore.is_ready() else 0
    return chunk_count > 0 and not bm25_index_loaded()


def _search_results_payload(
    *,
    query: str,
    org_id: str,
    scope_node_id: str,
    outcome: ScopedSearchOutcome,
    agentic_trace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta = outcome.retrieval_meta
    metadata: dict[str, object] = {"bm25_stale": _bm25_stale_flag()}
    if meta is not None:
        metadata = retrieval_metadata_payload(meta)
    return {
        "query": query,
        "org_id": org_id,
        "scope_node_id": scope_node_id,
        "project_ids": outcome.project_ids,
        "status": outcome.status,
        "message": outcome.message,
        "total_found": len(outcome.hits),
        "metadata": metadata,
        "results": [
            {
                "project_id": hit.project_id,
                "document": hit.result.document,
                "source": hit.result.source,
                "doc_type": hit.result.doc_type,
                "page": hit.result.page,
                "score": hit.result.rerank_score,
                "vector_score": float(getattr(hit.result, "vector_score", 0.0) or 0.0),
                "rerank_score": float(getattr(hit.result, "rerank_score", 0.0) or 0.0),
                "chunk_id": str(getattr(hit.result, "chunk_id", "") or ""),
                "bboxes": list(getattr(hit.result, "bboxes", None) or []),
                "section_heading": str(getattr(hit.result, "section_heading", "") or ""),
            }
            for hit in outcome.hits
        ],
        **({"agentic_trace": agentic_trace} if agentic_trace is not None else {}),
    }


def _execute_org_agentic_search(
    scope: OrgScopeContext,
    *,
    query: str,
    max_results: int,
    where: dict[str, Any] | None,
    max_steps: int = 3,
) -> tuple[ScopedSearchOutcome, dict[str, Any]]:
    from local_rag.retrieval.agentic import run_agentic_retrieval

    def _scoped_search_fn(sub_query: str, top_k: int, sub_where: dict[str, Any] | None):
        sub_outcome = execute_scoped_search(
            scope.project_ids,
            query=sub_query,
            max_results=top_k,
            where=sub_where,
            scope_node_id=scope.scope_node_id,
        )
        if sub_outcome.status == "isolation_error":
            raise OrgIsolationError(sub_outcome.message or "Organization isolation error.")
        results = []
        for hit in sub_outcome.hits:
            if not hit.result.project_id:
                hit.result.project_id = hit.project_id
            results.append(hit.result)
        return results

    agentic_res = run_agentic_retrieval(
        question=query,
        org_id=scope.org_id,
        max_results=max_results,
        where=where,
        search_fn=_scoped_search_fn,
        max_steps=max_steps,
    )
    hits = [
        ScopedSearchHit(
            project_id=str(r.project_id or (scope.project_ids[0] if scope.project_ids else "")),
            result=r,
        )
        for r in agentic_res.outcome.results
    ]
    scoped_outcome = ScopedSearchOutcome(
        status=agentic_res.outcome.status,
        message=agentic_res.outcome.message,
        hits=hits,
        project_ids=list(scope.project_ids),
        summary=ScopedSearchSummary(
            projects_searched=len(scope.project_ids),
            projects_ok=len({h.project_id for h in hits if h.project_id}),
            projects_empty=max(0, len(scope.project_ids) - len({h.project_id for h in hits if h.project_id})),
            projects_failed=0,
        ),
        retrieval_meta=agentic_res.outcome.metadata,
    )
    return scoped_outcome, agentic_res.trace.to_dict()


def run_org_search(
    scope: OrgScopeContext,
    *,
    query: str,
    max_results: int,
    where: dict[str, Any] | None,
    query_variants: list[str] | None = None,
    agentic: bool = False,
    agentic_max_steps: int = 3,
    include_low_confidence: bool = False,
) -> dict[str, Any]:
    if not scope.project_ids:
        log.warning("Org search scope is empty org_id=%s scope_node_id=%s", scope.org_id, scope.scope_node_id)
        return _search_results_payload(
            query=query,
            org_id=scope.org_id,
            scope_node_id=scope.scope_node_id,
            outcome=ScopedSearchOutcome(
                status="empty_scope",
                message="No collections in scope for this organization.",
                hits=[],
                project_ids=[],
                summary=None,
            ),
        )
    agentic_trace: dict[str, Any] | None = None
    try:
        if agentic:
            outcome, agentic_trace = _execute_org_agentic_search(
                scope,
                query=query,
                max_results=max_results,
                where=where,
                max_steps=agentic_max_steps,
            )
        else:
            outcome = execute_scoped_search(
                scope.project_ids,
                query=query,
                max_results=max_results,
                where=where,
                scope_node_id=scope.scope_node_id,
                query_variants=query_variants,
                include_low_confidence=include_low_confidence,
            )
    except Exception as exc:
        log.error("Org search failed org_id=%s scope_node_id=%s error=%s", scope.org_id, scope.scope_node_id, exc, exc_info=True)
        raise
    if outcome.status == "isolation_error":
        raise OrgIsolationError(outcome.message or "Organization isolation error.")
    return _search_results_payload(
        query=query,
        org_id=scope.org_id,
        scope_node_id=scope.scope_node_id,
        outcome=outcome,
        agentic_trace=agentic_trace,
    )


def prepare_org_generate(
    scope: OrgScopeContext,
    *,
    question: str,
    max_results: int,
    where: dict[str, Any] | None,
    query_variants: list[str] | None = None,
    agentic: bool = False,
    agentic_max_steps: int = 3,
) -> ScopedGenerateContext:
    try:
        if agentic:
            from local_rag.project.loader import load_manifest
            from local_rag.workspace.scoped_generate import (
                ScopedGeneratePlan,
                _display_name_for_project,
                _retrieval_outcome_from_hits,
                resolve_generator_project_id,
            )

            search_outcome, agentic_trace = _execute_org_agentic_search(
                scope,
                query=question,
                max_results=max_results,
                where=where,
                max_steps=agentic_max_steps,
            )
            retrieval_outcome = _retrieval_outcome_from_hits(search_outcome, search_outcome.hits)
            if search_outcome.retrieval_meta is not None:
                retrieval_outcome.metadata = search_outcome.retrieval_meta
            gen_pid = resolve_generator_project_id(scope.scope_node_id, search_outcome.hits)
            gen_manifest = load_manifest(gen_pid) if gen_pid else None
            plan = ScopedGeneratePlan(
                scope_node_id=scope.scope_node_id,
                scope_node_type="org",
                generator_project_id=gen_pid,
                generator_display_name=_display_name_for_project(gen_pid) if gen_pid else None,
                project_ids=list(scope.project_ids),
            )
            ctx = ScopedGenerateContext(
                plan=plan,
                search_outcome=search_outcome,
                retrieval_outcome=retrieval_outcome,
                ranked_results=[h.result for h in search_outcome.hits],
                manifest=gen_manifest.to_dict() if gen_manifest is not None else None,
            )
            ctx.agentic_trace = agentic_trace  # type: ignore[attr-defined]
            return ctx
        ctx = prepare_scoped_generate(
            scope_node_id=scope.scope_node_id,
            query=question,
            max_results=max_results,
            where=where,
            query_variants=query_variants,
            project_ids=scope.project_ids,
        )
        if ctx.search_outcome.status == "isolation_error":
            raise OrgIsolationError(ctx.search_outcome.message or "Organization isolation error.")
        return ctx
    except Exception as exc:
        log.error("Org generate prepare failed org_id=%s scope_node_id=%s error=%s", scope.org_id, scope.scope_node_id, exc, exc_info=True)
        raise


def org_generate_payload(
    *,
    question: str,
    ctx: ScopedGenerateContext,
    answer: str | None,
    generation_ms: float,
    org_id: str,
    scope_node_id: str,
) -> dict[str, Any]:
    hits = ctx.search_outcome.hits
    sources = list({hit.result.source for hit in hits})
    safe_answer = sanitize_generation_answer(answer)
    meta = ctx.retrieval_outcome.metadata
    return {
        "question": question,
        "query": question,
        "answer": safe_answer,
        "sources": sources,
        "org_id": org_id,
        "scope_node_id": scope_node_id,
        "project_ids": ctx.search_outcome.project_ids,
        "generator_project_id": ctx.plan.generator_project_id,
        "generator_display_name": ctx.plan.generator_display_name,
        "status": resolve_generation_api_status(ctx.search_outcome.status, safe_answer),
        "message": ctx.search_outcome.message,
        "total_found": len(hits),
        "generation_ms": generation_ms,
        "metadata": {
            "variant_count": meta.variant_count,
            "variant_failures": meta.variant_failures,
            "candidate_count": meta.candidate_count,
            "rerank_count": meta.rerank_count,
            "source_count": meta.source_count,
            "retrieval_ms": meta.total_ms,
            "rerank_ms": 0.0,
            "total_ms": meta.total_ms,
            "top_score": meta.top_score,
            "used_rescue": False,
            "generation_ms": generation_ms,
            "bm25_stale": _bm25_stale_flag(),
        },
        "results": [
            {
                "project_id": hit.project_id,
                "document": hit.result.document,
                "source": hit.result.source,
                "doc_type": hit.result.doc_type,
                "page": hit.result.page,
                "score": hit.result.rerank_score,
                "vector_score": float(getattr(hit.result, "vector_score", 0.0) or 0.0),
                "rerank_score": float(getattr(hit.result, "rerank_score", 0.0) or 0.0),
                "chunk_id": str(getattr(hit.result, "chunk_id", "") or ""),
                "bboxes": list(getattr(hit.result, "bboxes", None) or []),
                "section_heading": str(getattr(hit.result, "section_heading", "") or ""),
            }
            for hit in hits
        ],
        "faithfulness": evaluate_faithfulness(safe_answer, [hit.result for hit in hits]).to_dict(),
        **({"agentic_trace": getattr(ctx, "agentic_trace", None)} if getattr(ctx, "agentic_trace", None) is not None else {}),
    }


async def run_org_generate(
    scope: OrgScopeContext,
    *,
    question: str,
    max_results: int,
    where: dict[str, Any] | None,
    query_variants: list[str] | None = None,
    agentic: bool = False,
    agentic_max_steps: int = 3,
) -> dict[str, Any]:
    started = time.perf_counter()
    ctx = prepare_org_generate(
        scope,
        question=question,
        max_results=max_results,
        where=where,
        query_variants=query_variants,
        agentic=agentic,
        agentic_max_steps=agentic_max_steps,
    )
    if ctx.search_outcome.status in RETRIEVAL_NO_LLM_STATUSES:
        return org_generate_payload(
            question=question,
            ctx=ctx,
            answer="Information not found in knowledge base.",
            generation_ms=0.0,
            org_id=scope.org_id,
            scope_node_id=scope.scope_node_id,
        )
    parts: list[str] = []
    try:
        async for token in stream_scoped_answer(ctx, question=question):
            parts.append(token)
    except Exception as exc:
        log.error("Org generate stream failed org_id=%s scope_node_id=%s error=%s", scope.org_id, scope.scope_node_id, exc, exc_info=True)
        raise
    answer = finalize_scoped_answer(parts, ctx)
    generation_ms = (time.perf_counter() - started) * 1000
    return org_generate_payload(
        question=question,
        ctx=ctx,
        answer=answer,
        generation_ms=generation_ms,
        org_id=scope.org_id,
        scope_node_id=scope.scope_node_id,
    )


async def stream_org_generate_tokens(
    ctx: ScopedGenerateContext,
    *,
    question: str,
    org_id: str = "",
    scope_node_id: str = "",
):
    if ctx.search_outcome.status in RETRIEVAL_NO_LLM_STATUSES:
        yield "Information not found in knowledge base."
        return
    try:
        async for token in stream_scoped_answer(ctx, question=question):
            yield token
    except Exception as exc:
        log.error("Org generate token stream failed org_id=%s scope_node_id=%s error=%s", org_id, scope_node_id, exc, exc_info=True)
        raise
