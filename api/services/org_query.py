"""Organization-scoped search and generate across multiple project scopes."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from local_rag.generation.status import RETRIEVAL_NO_LLM_STATUSES, resolve_generation_api_status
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
from local_rag.tool_output_sanitize import sanitize_generation_answer
from local_rag.workspace.scoped_generate import (
    ScopedGenerateContext,
    finalize_scoped_answer,
    prepare_scoped_generate,
    stream_scoped_answer,
)
from local_rag.workspace.scoped_search import ScopedSearchOutcome, execute_scoped_search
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


def build_chroma_where(
    filters: OrgQueryFilters,
    org_id: str,
    project_ids: list[str],
) -> dict[str, Any] | None:
    from local_rag.index.chroma_filters import build_chroma_where as _build

    return _build(
        filter_source=filters.filter_source,
        filter_doc_type=filters.filter_doc_type,
        filter_team=filters.filter_team,
        filter_doc_year=filters.filter_doc_year,
        filter_corpus_type=filters.filter_corpus_type,
        filter_business_unit=filters.filter_business_unit,
        filter_sheet_name=filters.filter_sheet_name,
        filter_chunk_kind=filters.filter_chunk_kind,
        filter_group_label=filters.filter_group_label,
        filter_absent_in=filters.filter_absent_in,
        filter_period=filters.filter_period,
        org_id=org_id,
        project_ids=project_ids,
    )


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
                "score": hit.result.rerank_score,
            }
            for hit in outcome.hits
        ],
    }


def run_org_search(
    scope: OrgScopeContext,
    *,
    query: str,
    max_results: int,
    where: dict[str, Any] | None,
    query_variants: list[str] | None = None,
) -> dict[str, Any]:
    if not scope.project_ids:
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
    outcome = execute_scoped_search(
        scope.project_ids,
        query=query,
        max_results=max_results,
        where=where,
        scope_node_id=scope.scope_node_id,
        query_variants=query_variants,
    )
    return _search_results_payload(
        query=query,
        org_id=scope.org_id,
        scope_node_id=scope.scope_node_id,
        outcome=outcome,
    )


def prepare_org_generate(
    scope: OrgScopeContext,
    *,
    question: str,
    max_results: int,
    where: dict[str, Any] | None,
    query_variants: list[str] | None = None,
) -> ScopedGenerateContext:
    return prepare_scoped_generate(
        scope_node_id=scope.scope_node_id,
        query=question,
        max_results=max_results,
        where=where,
        query_variants=query_variants,
    )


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
                "score": hit.result.rerank_score,
            }
            for hit in hits
        ],
    }


async def run_org_generate(
    scope: OrgScopeContext,
    *,
    question: str,
    max_results: int,
    where: dict[str, Any] | None,
    query_variants: list[str] | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    ctx = prepare_org_generate(
        scope,
        question=question,
        max_results=max_results,
        where=where,
        query_variants=query_variants,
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
    async for token in stream_scoped_answer(ctx, question=question):
        parts.append(token)
    answer = finalize_scoped_answer(parts)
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
):
    if ctx.search_outcome.status in RETRIEVAL_NO_LLM_STATUSES:
        yield "Information not found in knowledge base."
        return
    async for token in stream_scoped_answer(ctx, question=question):
        yield token
