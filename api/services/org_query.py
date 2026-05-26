"""Organization-scoped search and generate (unified org vector store)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from local_rag.generation.status import RETRIEVAL_NO_LLM_STATUSES, resolve_generation_api_status
from local_rag.org.isolation import OrgIsolationError, assert_node_in_org, assert_org_id
from local_rag.tool_output_sanitize import sanitize_generation_answer
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.operations import collection_project_ids_for_scope
from local_rag.workspace.org import project_ids_for_org
from local_rag.workspace.scoped_generate import (
    ScopedGenerateContext,
    finalize_scoped_answer,
    prepare_scoped_generate,
    stream_scoped_answer,
)
from local_rag.workspace.scoped_search import ScopedSearchOutcome, execute_scoped_search


@dataclass(frozen=True)
class OrgScopeContext:
    org_id: str
    scope_node_id: str
    project_ids: list[str]


@dataclass(frozen=True)
class OrgQueryFilters:
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None


def resolve_org_scope(org_id: str, scope_node_id: str | None) -> OrgScopeContext:
    assert_org_id(org_id)
    manifest = load_workspace()
    if scope_node_id:
        assert_node_in_org(scope_node_id, org_id)
        resolved_scope = scope_node_id
        project_ids = collection_project_ids_for_scope(resolved_scope)
    else:
        root = manifest.org_root(org_id)
        if root is None:
            raise ValueError(f"Organization not found: {org_id}")
        resolved_scope = root.id
        project_ids = project_ids_for_org(org_id)
    return OrgScopeContext(
        org_id=org_id,
        scope_node_id=resolved_scope,
        project_ids=project_ids,
    )


def build_chroma_where(filters: OrgQueryFilters, project_ids: list[str]) -> dict[str, Any] | None:
    from local_rag.index.chroma_filters import build_chroma_where

    return build_chroma_where(
        filter_source=filters.filter_source,
        filter_doc_type=filters.filter_doc_type,
        filter_team=filters.filter_team,
        filter_doc_year=filters.filter_doc_year,
        filter_corpus_type=filters.filter_corpus_type,
        filter_business_unit=filters.filter_business_unit,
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
    return {
        "query": query,
        "org_id": org_id,
        "scope_node_id": scope_node_id,
        "project_ids": outcome.project_ids,
        "status": outcome.status,
        "message": outcome.message,
        "total_found": len(outcome.hits),
        "metadata": {"bm25_stale": _bm25_stale_flag()},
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
) -> ScopedGenerateContext:
    return prepare_scoped_generate(
        scope_node_id=scope.scope_node_id,
        query=question,
        max_results=max_results,
        where=where,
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
) -> dict[str, Any]:
    started = time.perf_counter()
    ctx = prepare_org_generate(
        scope,
        question=question,
        max_results=max_results,
        where=where,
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
