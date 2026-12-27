"""Phased helpers for adaptive retrieval orchestration."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from local_rag import vectorstore
from local_rag.core.context import RAGContext
from local_rag.core.rag_config import RetrievalConfig
from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError
from local_rag.tool_output_sanitize import sanitize_retrieval_documents
from local_rag.trace import TraceCollector


@dataclass
class RetrievalPlan:
    query_route: str
    rrf_dense_weight: float | None
    rrf_sparse_weight: float | None
    subqueries: list[str]


@dataclass
class RankedPhase:
    ranked: list
    reranker_used: bool
    rerank_ms: float
    top_score: float
    status: str
    message: str
    diagnostics: Any


@dataclass
class KbPreflight:
    bm25_stale: bool
    skipped_large_corpus: bool


def resolve_context(ctx: RAGContext | None) -> RAGContext:
    if ctx is not None:
        return ctx
    from local_rag.core.active_context import get_active_context

    return get_active_context()


def preflight_kb(*, skipped_large_corpus: bool) -> KbPreflight:
    if not vectorstore.is_ready():
        raise KBNotReadyError("Knowledge base is not ready.")
    chunk_count = vectorstore.status().chunk_count
    if chunk_count == 0:
        raise EmptyKBError("Knowledge base is ready but empty.")
    return KbPreflight(
        bm25_stale=chunk_count > 0 and not vectorstore.bm25_index_loaded(),
        skipped_large_corpus=skipped_large_corpus,
    )


def build_retrieval_plan(query: str, retrieval_cfg: RetrievalConfig) -> RetrievalPlan:
    from local_rag.retrieval.adaptive_policy import (
        resolve_mode,
        should_apply_query_routing,
        should_classify_query_route,
    )
    from local_rag.retrieval.multi_hop import decompose_subqueries
    from local_rag.retrieval.query_routing import classify_query_route, resolve_route_weights

    query_route = "general"
    rrf_dense_weight: float | None = None
    rrf_sparse_weight: float | None = None
    if should_classify_query_route(retrieval_cfg.query_routing_mode):
        query_route = classify_query_route(query)
        if should_apply_query_routing(retrieval_cfg.query_routing_mode, query_route):
            _, rrf_dense_weight, rrf_sparse_weight = resolve_route_weights(query, retrieval_cfg)
    subqueries: list[str] = []
    if resolve_mode(retrieval_cfg.multi_hop_mode) != "off":
        subqueries = decompose_subqueries(
            query,
            max_subqueries=retrieval_cfg.multi_hop_max_subqueries,
        )
    return RetrievalPlan(
        query_route=query_route,
        rrf_dense_weight=rrf_dense_weight,
        rrf_sparse_weight=rrf_sparse_weight,
        subqueries=subqueries,
    )


def run_hybrid_search(
    *,
    query: str,
    query_variants: list[str] | None,
    max_results: int,
    where: dict | None,
    retrieval_cfg: RetrievalConfig,
    plan: RetrievalPlan,
    trace: TraceCollector,
) -> tuple[list, Any, float, Any]:
    trace.start("expand_query")
    expansion = vectorstore.expand_query_for_search(
        query,
        query_variants or None,
        mode=retrieval_cfg.query_variant_mode,
    )
    trace.end("expand_query", variant_count=len(expansion.search_variants))
    retrieval_start = time.perf_counter()
    trace.start("hybrid_search")
    raw_results, diagnostics = vectorstore.search_with_diagnostics(
        expansion.search_variants,
        top_n=max_results,
        where=where,
        rrf_dense_weight=plan.rrf_dense_weight,
        rrf_sparse_weight=plan.rrf_sparse_weight,
    )
    retrieval_ms = (time.perf_counter() - retrieval_start) * 1000
    trace.end("hybrid_search", candidates=diagnostics.candidate_count)
    return raw_results, diagnostics, retrieval_ms, expansion


def maybe_apply_multi_hop(
    *,
    trace: TraceCollector,
    query: str,
    query_variants: list[str] | None,
    max_results: int,
    where: dict | None,
    retrieval_cfg: RetrievalConfig,
    plan: RetrievalPlan,
    raw_results: list,
    diagnostics: Any,
    retrieval_ms: float,
    ran_multi_hop: bool,
    deferred: bool = False,
    status: str | None = None,
) -> tuple[list, Any, float, bool]:
    from local_rag.retrieval.adaptive_policy import should_run_multi_hop
    from local_rag.retrieval.multi_hop_search import run_multi_hop_search

    subquery_count = len(plan.subqueries)
    if deferred:
        should_hop = (
            not ran_multi_hop
            and bool(plan.subqueries)
            and should_run_multi_hop(
                retrieval_cfg.multi_hop_mode,
                subquery_count=subquery_count,
                status=status,
                query=query,
            )
        )
    else:
        should_hop = should_run_multi_hop(
            retrieval_cfg.multi_hop_mode,
            subquery_count=subquery_count,
            query=query,
        )
    if ran_multi_hop or not plan.subqueries or not should_hop:
        return raw_results, diagnostics, retrieval_ms, ran_multi_hop
    trace.start("multi_hop")
    raw_results, diagnostics, retrieval_ms = run_multi_hop_search(
        subqueries=plan.subqueries,
        query_variants=query_variants,
        max_results=max_results,
        where=where,
        rrf_dense_weight=plan.rrf_dense_weight,
        rrf_sparse_weight=plan.rrf_sparse_weight,
        query_variant_mode=retrieval_cfg.query_variant_mode,
        raw_results=raw_results,
        retrieval_ms=retrieval_ms,
        diagnostics=diagnostics,
    )
    trace.end("multi_hop", subquery_count=subquery_count, merged_candidates=len(raw_results))
    return raw_results, diagnostics, retrieval_ms, True


def _dominant_corpus_type(results: list) -> str | None:
    counts: dict[str, int] = {}
    for res in results:
        corpus_type = str(getattr(res, "corpus_type", "") or "").strip()
        if corpus_type:
            counts[corpus_type] = counts.get(corpus_type, 0) + 1
    if not counts:
        return None
    return max(counts, key=counts.get)


def _effective_rerank_instruction(raw_results: list, retrieval_cfg: RetrievalConfig) -> str:
    from local_rag.org.context import get_active_org_id
    from local_rag.prompt.rerank import resolve_rerank_instruction

    return resolve_rerank_instruction(
        org_id=get_active_org_id(),
        corpus_type=_dominant_corpus_type(raw_results),
        project_instruction=retrieval_cfg.rerank_instruction,
    )


def _filter_candidates_by_acl(raw_results: list) -> tuple[list, int]:
    from local_rag.security.document_acl import filter_results_by_document_acl

    pre_count = len(raw_results)
    allowed = filter_results_by_document_acl(raw_results)
    return allowed, pre_count - len(allowed)


def _rescue_improves_phase(primary: RankedPhase, rescue: RankedPhase) -> bool:
    if rescue.status == "ok" and primary.status != "ok":
        return True
    if primary.status == "ok" and rescue.status != "ok":
        return False
    if rescue.ranked and not primary.ranked:
        return True
    if primary.ranked and not rescue.ranked:
        return False
    return rescue.top_score > primary.top_score


def rerank_and_resolve(
    *,
    trace: TraceCollector,
    reranker_impl: Any,
    query: str,
    raw_results: list,
    max_results: int,
    retrieval_cfg: RetrievalConfig,
    diagnostics: Any,
    threshold: float,
    rerank_query: str | None,
    rerank_ms: float = 0.0,
    rescue: bool = False,
    pre_filtered_acl: bool = False,
) -> RankedPhase:
    from local_rag.retrieval import _rerank_with_fallback, _resolve_retrieval_status

    if pre_filtered_acl:
        authorized_raw = raw_results
    else:
        authorized_raw, _dropped = _filter_candidates_by_acl(raw_results)
    rerank_start = time.perf_counter()
    trace.start("rerank")
    rerank_instruction = _effective_rerank_instruction(authorized_raw, retrieval_cfg)
    ranked, reranker_used = _rerank_with_fallback(
        reranker_impl,
        query=query,
        raw_results=authorized_raw,
        top_n=max_results,
        instruction=rerank_instruction,
        rerank_query=rerank_query,
    )
    rerank_ms += (time.perf_counter() - rerank_start) * 1000
    trace.end("rerank", result_count=len(ranked))
    top_score = ranked[0].rerank_score if ranked else 0.0
    status, message = _resolve_retrieval_status(
        ranked,
        diagnostics,
        threshold,
        retrieval_cfg,
        rescue=rescue,
        reranker_used=reranker_used,
    )
    return RankedPhase(
        ranked=ranked,
        reranker_used=reranker_used,
        rerank_ms=rerank_ms,
        top_score=top_score,
        status=status,
        message=message,
        diagnostics=diagnostics,
    )


def maybe_apply_rescue(
    *,
    query: str,
    query_variants: list[str] | None,
    max_results: int,
    fetch_k: int | None = None,
    where: dict | None,
    retrieval_cfg: RetrievalConfig,
    plan: RetrievalPlan,
    reranker_impl: Any,
    trace: TraceCollector,
    phase: RankedPhase,
    threshold: float,
    retrieval_ms: float,
) -> tuple[RankedPhase, float, bool, int]:
    from local_rag.retrieval.adaptive_policy import should_run_rescue

    if not should_run_rescue(
        retrieval_cfg.rescue_mode,
        status=phase.status,
        top_score=phase.top_score,
        threshold=threshold,
        confidence_margin=retrieval_cfg.confidence_margin,
        has_candidates=bool(phase.ranked),
    ):
        return phase, retrieval_ms, False, 0
    rescue_expansion = vectorstore.expand_query_for_search(
        query,
        query_variants or None,
        mode=retrieval_cfg.rescue_variant_mode,
    )
    base_k = fetch_k if fetch_k is not None else _acl_overfetch_top_k(max_results)
    rescue_top_n = min(base_k * retrieval_cfg.rescue_topn_multiplier, 200)
    retrieval_start = time.perf_counter()
    rescue_raw, rescue_diagnostics = vectorstore.search_with_diagnostics(
        rescue_expansion.search_variants,
        top_n=rescue_top_n,
        where=where,
        rrf_dense_weight=plan.rrf_dense_weight,
        rrf_sparse_weight=plan.rrf_sparse_weight,
    )
    retrieval_ms += (time.perf_counter() - retrieval_start) * 1000
    rescue_allowed, rescue_dropped = _filter_candidates_by_acl(rescue_raw)
    rescue_phase = rerank_and_resolve(
        trace=trace,
        reranker_impl=reranker_impl,
        query=query,
        raw_results=rescue_allowed,
        max_results=max_results,
        retrieval_cfg=retrieval_cfg,
        diagnostics=rescue_diagnostics,
        threshold=threshold,
        rerank_query=rescue_expansion.rerank_query,
        rerank_ms=phase.rerank_ms,
        rescue=True,
        pre_filtered_acl=True,
    )
    if _rescue_improves_phase(phase, rescue_phase):
        return rescue_phase, retrieval_ms, True, rescue_dropped
    kept = RankedPhase(
        ranked=phase.ranked,
        reranker_used=phase.reranker_used,
        rerank_ms=rescue_phase.rerank_ms,
        top_score=phase.top_score,
        status=phase.status,
        message=phase.message,
        diagnostics=phase.diagnostics,
    )
    return kept, retrieval_ms, True, rescue_dropped


def _acl_overfetch_top_k(max_results: int) -> int:
    """Overfetch candidates for non-admin principals so restricted chunks cannot starve top-K."""
    from local_rag.security.request_principal import get_request_principal

    principal = get_request_principal()
    if principal is not None and principal.is_platform_admin:
        return max_results
    return min(max(max_results * 4, max_results + 20), 200)


def apply_acl_filter(
    phase: RankedPhase,
    *,
    retrieval_cfg: RetrievalConfig | None = None,
    threshold: float | None = None,
    max_results: int | None = None,
) -> tuple[RankedPhase, int]:
    from local_rag.retrieval import _passes_confidence_gate
    from local_rag.security.document_acl import filter_results_by_document_acl

    pre_acl_count = len(phase.ranked)
    ranked = filter_results_by_document_acl(phase.ranked)
    acl_filtered_count = pre_acl_count - len(ranked)
    if max_results is not None and max_results > 0 and len(ranked) > max_results:
        ranked = ranked[:max_results]
    status = phase.status
    message = phase.message
    top_score = phase.top_score
    if acl_filtered_count > 0 and not ranked:
        status = "no_match"
        message = "No relevant results matched your query."
    elif ranked:
        top_score = ranked[0].rerank_score
        if (
            phase.reranker_used
            and retrieval_cfg is not None
            and threshold is not None
            and status == "ok"
            and not _passes_confidence_gate(
                ranked,
                threshold,
                confidence_margin=retrieval_cfg.confidence_margin,
            )
        ):
            status = "no_match"
            message = (
                f"Top relevance score below threshold "
                f"({top_score:.3f} < {threshold:.3f})."
            )
    return RankedPhase(
        ranked=ranked,
        reranker_used=phase.reranker_used,
        rerank_ms=phase.rerank_ms,
        top_score=top_score,
        status=status,
        message=message,
        diagnostics=phase.diagnostics,
    ), acl_filtered_count


def finalize_retrieval_outcome(
    *,
    query: str,
    plan: RetrievalPlan,
    preflight: KbPreflight,
    phase: RankedPhase,
    retrieval_cfg: RetrievalConfig,
    threshold: float,
    retrieval_ms: float,
    used_rescue: bool,
    acl_filtered_count: int,
    total_start: float,
    trace: TraceCollector,
) -> Any:
    from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome, _log_no_match_forensics
    from local_rag.telemetry.metrics import record_retrieval
    from local_rag.telemetry.trace_export import export_trace_spans
    from local_rag.telemetry.usage import snapshot_usage

    if phase.status == "no_match":
        _log_no_match_forensics(
            query=query,
            message=phase.message,
            ranked=phase.ranked,
            diagnostics=phase.diagnostics,
            threshold=threshold,
            retrieval_cfg=retrieval_cfg,
        )
    total_ms = (time.perf_counter() - total_start) * 1000
    usage = snapshot_usage()
    metadata = RetrievalMetadata(
        variant_count=phase.diagnostics.variant_count,
        variant_failures=phase.diagnostics.variant_failures,
        candidate_count=phase.diagnostics.candidate_count,
        rerank_count=len(phase.ranked),
        source_count=len({result.source for result in phase.ranked}),
        retrieval_ms=round(retrieval_ms, 2),
        rerank_ms=round(phase.rerank_ms, 2),
        total_ms=round(total_ms, 2),
        top_score=round(phase.top_score, 4),
        used_rescue=used_rescue,
        bm25_stale=preflight.bm25_stale,
        skipped_large_corpus=preflight.skipped_large_corpus,
        confidence_threshold=round(threshold, 4),
        confidence_margin=round(retrieval_cfg.confidence_margin, 4),
        embed_tokens=usage.embed_tokens,
        rerank_tokens=usage.rerank_tokens,
        llm_input_tokens=usage.llm_input_tokens,
        llm_output_tokens=usage.llm_output_tokens,
        acl_filtered_count=acl_filtered_count,
        query_route=plan.query_route,
        multi_hop_subqueries=len(plan.subqueries),
        query_routing_mode=retrieval_cfg.query_routing_mode,
        multi_hop_mode=retrieval_cfg.multi_hop_mode,
        rescue_mode=retrieval_cfg.rescue_mode,
        no_match_forensics_mode=retrieval_cfg.no_match_forensics_mode,
    )
    sanitized_ranked = sanitize_retrieval_documents(phase.ranked)
    record_retrieval(status=phase.status, latency_seconds=total_ms / 1000.0)
    spans = trace.spans()
    from local_rag.org.context import get_active_org_id

    export_trace_spans(spans, org_id=get_active_org_id())
    return RetrievalOutcome(
        status=phase.status,
        message=phase.message,
        results=sanitized_ranked,
        metadata=metadata,
        traces=spans,
    )


def execute_retrieval_pipeline(
    *,
    query: str,
    max_results: int,
    where: dict | None,
    query_variants: list[str] | None,
    ctx: RAGContext | None,
    empty_outcome,
    bm25_skipped_large_corpus,
) -> Any:
    ctx = resolve_context(ctx)
    retrieval_cfg = ctx.config.retrieval
    threshold = retrieval_cfg.confidence_threshold
    trace = TraceCollector()
    total_start = time.perf_counter()

    if not (query or "").strip():
        return empty_outcome("no_match", "Query is empty.")

    preflight = preflight_kb(skipped_large_corpus=bm25_skipped_large_corpus())
    plan = build_retrieval_plan(query, retrieval_cfg)
    fetch_k = _acl_overfetch_top_k(max_results)
    raw_results, diagnostics, retrieval_ms, expansion = run_hybrid_search(
        query=query,
        query_variants=query_variants,
        max_results=fetch_k,
        where=where,
        retrieval_cfg=retrieval_cfg,
        plan=plan,
        trace=trace,
    )
    raw_results, diagnostics, retrieval_ms, ran_multi_hop = maybe_apply_multi_hop(
        trace=trace,
        query=query,
        query_variants=query_variants,
        max_results=fetch_k,
        where=where,
        retrieval_cfg=retrieval_cfg,
        plan=plan,
        raw_results=raw_results,
        diagnostics=diagnostics,
        retrieval_ms=retrieval_ms,
        ran_multi_hop=False,
    )
    raw_results, acl_filtered_count = _filter_candidates_by_acl(raw_results)
    phase = rerank_and_resolve(
        trace=trace,
        reranker_impl=ctx.reranker,
        query=query,
        raw_results=raw_results,
        max_results=max_results,
        retrieval_cfg=retrieval_cfg,
        diagnostics=diagnostics,
        threshold=threshold,
        rerank_query=expansion.rerank_query,
        pre_filtered_acl=True,
    )
    hop_before = ran_multi_hop
    raw_results, diagnostics, retrieval_ms, ran_multi_hop = maybe_apply_multi_hop(
        trace=trace,
        query=query,
        query_variants=query_variants,
        max_results=fetch_k,
        where=where,
        retrieval_cfg=retrieval_cfg,
        plan=plan,
        raw_results=raw_results,
        diagnostics=diagnostics,
        retrieval_ms=retrieval_ms,
        ran_multi_hop=ran_multi_hop,
        deferred=True,
        status=phase.status,
    )
    if ran_multi_hop and not hop_before:
        raw_results, hop_dropped = _filter_candidates_by_acl(raw_results)
        acl_filtered_count += hop_dropped
        phase = rerank_and_resolve(
            trace=trace,
            reranker_impl=ctx.reranker,
            query=query,
            raw_results=raw_results,
            max_results=max_results,
            retrieval_cfg=retrieval_cfg,
            diagnostics=diagnostics,
            threshold=threshold,
            rerank_query=expansion.rerank_query,
            rerank_ms=phase.rerank_ms,
            pre_filtered_acl=True,
        )
    phase, retrieval_ms, used_rescue, rescue_dropped = maybe_apply_rescue(
        query=query,
        query_variants=query_variants,
        max_results=max_results,
        fetch_k=fetch_k,
        where=where,
        retrieval_cfg=retrieval_cfg,
        plan=plan,
        reranker_impl=ctx.reranker,
        trace=trace,
        phase=phase,
        threshold=threshold,
        retrieval_ms=retrieval_ms,
    )
    acl_filtered_count += rescue_dropped
    if len(phase.ranked) > max_results:
        phase = RankedPhase(
            ranked=phase.ranked[:max_results],
            reranker_used=phase.reranker_used,
            rerank_ms=phase.rerank_ms,
            top_score=phase.top_score,
            status=phase.status,
            message=phase.message,
            diagnostics=phase.diagnostics,
        )
    return finalize_retrieval_outcome(
        query=query,
        plan=plan,
        preflight=preflight,
        phase=phase,
        retrieval_cfg=retrieval_cfg,
        threshold=threshold,
        retrieval_ms=retrieval_ms,
        used_rescue=used_rescue,
        acl_filtered_count=acl_filtered_count,
        total_start=total_start,
        trace=trace,
    )
