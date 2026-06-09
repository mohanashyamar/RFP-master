"""
core/retrieval.py
-----------------
Shared adaptive retrieval orchestration for API and MCP callers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time

from local_rag import vectorstore
from local_rag.core.context import RAGContext
from local_rag.core.rag_config import RetrievalConfig
from local_rag.logger import log
from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError, RetrievalError
from local_rag.security.log_policy import format_query_for_log
from local_rag.tool_output_sanitize import sanitize_retrieval_documents
from local_rag.trace import TraceCollector, TraceSpan


@dataclass
class RetrievalMetadata:
    variant_count: int
    variant_failures: int
    candidate_count: int
    rerank_count: int
    source_count: int
    retrieval_ms: float
    rerank_ms: float
    total_ms: float
    top_score: float
    used_rescue: bool
    bm25_stale: bool = False
    skipped_large_corpus: bool = False
    confidence_threshold: float = 0.45
    confidence_margin: float = 0.05
    embed_tokens: int = 0
    rerank_tokens: int = 0
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0
    acl_filtered_count: int = 0
    query_route: str = "general"
    multi_hop_subqueries: int = 0
    query_routing_mode: str = "auto"
    multi_hop_mode: str = "auto"
    rescue_mode: str = "auto"
    no_match_forensics_mode: str = "auto"


@dataclass
class RetrievalOutcome:
    status: str
    message: str
    results: list
    metadata: RetrievalMetadata
    traces: list[TraceSpan] = field(default_factory=list)


def _empty_outcome(status: str, message: str, *, bm25_stale: bool = False) -> RetrievalOutcome:
    metadata = RetrievalMetadata(
        0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False, bm25_stale=bm25_stale,
    )
    return RetrievalOutcome(
        status=status,
        message=message,
        results=[],
        metadata=metadata,
    )


def _outcome_from_retrieval_error(exc: RetrievalError) -> RetrievalOutcome:
    if isinstance(exc, KBNotReadyError):
        return _empty_outcome("kb_not_ready", str(exc))
    if isinstance(exc, EmptyKBError):
        return _empty_outcome("empty_kb", str(exc))
    raise exc


def _log_no_match_forensics(
    *,
    query: str,
    message: str,
    ranked: list,
    diagnostics: vectorstore.SearchDiagnostics,
    threshold: float,
    retrieval_cfg: RetrievalConfig,
) -> None:
    from local_rag.retrieval.adaptive_policy import should_log_no_match_forensics
    from local_rag.security.log_policy import is_log_redaction_enabled

    if not should_log_no_match_forensics(
        retrieval_cfg.no_match_forensics_mode,
        status="no_match",
        log_redaction_enabled=is_log_redaction_enabled(),
    ):
        return
    top_k = retrieval_cfg.log_no_match_top_k
    snippet_max = retrieval_cfg.log_no_match_snippet_chars
    log.info(
        "RETRIEVAL no_match forensics | query=%r | threshold=%.3f | variant_count=%s | "
        "variant_failures=%s | candidate_count=%s | reranked=%s | message=%r",
        format_query_for_log(query),
        threshold,
        diagnostics.variant_count,
        diagnostics.variant_failures,
        diagnostics.candidate_count,
        len(ranked),
        message,
    )
    for idx, hit in enumerate(ranked[:top_k]):
        doc = hit.document or ""
        snippet = " ".join(doc.split())
        if len(snippet) > snippet_max:
            snippet = snippet[: snippet_max - 1] + "…"
        raw_logit = getattr(hit, "raw_rerank_logit", 0.0)
        log.info(
            "  no_match candidate[%s] rerank=%.3f raw_logit=%.3f vector=%.3f source=%r page=%s chunk_id=%r | %s",
            idx,
            hit.rerank_score,
            raw_logit,
            hit.vector_score,
            hit.source,
            hit.page,
            hit.chunk_id,
            snippet,
        )


def _resolve_retrieval_status(
    ranked: list,
    diagnostics: vectorstore.SearchDiagnostics,
    threshold: float,
    retrieval_cfg: RetrievalConfig,
    *,
    rescue: bool = False,
    reranker_used: bool = True,
) -> tuple[str, str]:
    """Map search/rerank output to legacy status + message."""
    top_score = ranked[0].rerank_score if ranked else 0.0
    if (
        diagnostics.variant_failures >= diagnostics.variant_count
        and diagnostics.variant_count > 0
    ):
        if rescue:
            return "retrieval_error", "Retrieval failed in both fast and rescue paths."
        return "retrieval_error", "All query variants failed during retrieval."
    if not ranked:
        if rescue:
            return "no_match", "No relevant content found after rescue retrieval."
        return "no_match", "No relevant content found in knowledge base."
    if reranker_used and not _passes_confidence_gate(
        ranked,
        threshold,
        confidence_margin=retrieval_cfg.confidence_margin,
    ):
        if rescue:
            return (
                "no_match",
                f"Rescue retrieval still below confidence threshold ({top_score:.3f}).",
            )
        return (
            "no_match",
            f"Top relevance score below threshold ({top_score:.3f} < {threshold:.3f}).",
        )
    if rescue:
        return "ok", "Retrieved relevant content using rescue retrieval."
    if not reranker_used:
        return "ok", "Retrieved relevant content (reranker unavailable; hybrid ordering)."
    return "ok", "Retrieved relevant content."


def _validate_rerank_results(ranked: object, reranker_impl: object) -> list:
    from local_rag.plugins.errors import PluginContractViolation

    if not isinstance(ranked, list):
        name = type(reranker_impl).__name__
        raise PluginContractViolation(
            f"Reranker {name} returned {type(ranked).__name__}, expected list",
        )
    return ranked


def _rerank_with_fallback(
    reranker_impl,
    *,
    query: str,
    raw_results: list,
    top_n: int,
    instruction: str,
    rerank_query: str | None,
) -> tuple[list, bool]:
    """Rerank when ready; otherwise sort by hybrid score (no bare reranker failure)."""
    is_ready = getattr(reranker_impl, "is_ready", None)
    if callable(is_ready) and not is_ready():
        log.warning("[retrieval] Reranker not ready; using vector-score ordering.")
        return _vector_only_ranking(raw_results, top_n=top_n), False
    try:
        ranked = reranker_impl.rerank(
            query,
            raw_results,
            top_n=top_n,
            instruction=instruction,
            rerank_query=rerank_query,
        )
        return _validate_rerank_results(ranked, reranker_impl), True
    except Exception as exc:
        from local_rag.plugins.errors import PluginContractViolation

        if isinstance(exc, PluginContractViolation):
            raise
        log.warning("[retrieval] Reranker failed (%s); using vector-score ordering.", exc)
        return _vector_only_ranking(raw_results, top_n=top_n), False


def _vector_only_ranking(raw_results: list, *, top_n: int) -> list:
    ordered = sorted(raw_results, key=lambda hit: getattr(hit, "vector_score", 0.0), reverse=True)
    limited = ordered[: max(1, top_n)]
    for hit in limited:
        hit.rerank_score = getattr(hit, "vector_score", 0.0)
    return limited


def _passes_confidence_gate(
    ranked: list,
    threshold: float,
    *,
    confidence_margin: float,
) -> bool:
    """Accept when top score clears threshold or leads #2 by margin (clustered scores)."""
    if not ranked:
        return False
    top_score = ranked[0].rerank_score
    if top_score >= threshold:
        return True
    margin = confidence_margin
    if len(ranked) >= 2 and (top_score - ranked[1].rerank_score) >= margin:
        return True
    return False


def execute_retrieval_strict(
    *,
    query: str,
    max_results: int,
    where: dict | None = None,
    query_variants: list[str] | None = None,
    ctx: RAGContext | None = None,
) -> RetrievalOutcome:
    """Like ``execute_retrieval`` but raises ``KBNotReadyError`` / ``EmptyKBError`` for HTTP 503."""
    return _execute_retrieval_impl(
        query=query,
        max_results=max_results,
        where=where,
        query_variants=query_variants,
        ctx=ctx,
    )


def execute_retrieval(
    *,
    query: str,
    max_results: int,
    where: dict | None = None,
    query_variants: list[str] | None = None,
    ctx: RAGContext | None = None,
) -> RetrievalOutcome:
    """Run retrieval; maps ``KBNotReadyError`` / ``EmptyKBError`` to legacy status outcomes."""
    try:
        return execute_retrieval_strict(
            query=query,
            max_results=max_results,
            where=where,
            query_variants=query_variants,
            ctx=ctx,
        )
    except (KBNotReadyError, EmptyKBError) as exc:
        return _outcome_from_retrieval_error(exc)


def _bm25_skipped_large_corpus() -> bool:
    from local_rag.retrieval.providers.registry import build_weighted_providers, get_bm25_provider
    from local_rag.runtime_config.access import active_rag_config

    providers = build_weighted_providers(active_rag_config().retrieval)
    bm25 = get_bm25_provider(providers)
    return bool(bm25 is not None and bm25.skipped_large_corpus)


def _execute_retrieval_impl(
    *,
    query: str,
    max_results: int,
    where: dict | None = None,
    query_variants: list[str] | None = None,
    ctx: RAGContext | None = None,
) -> RetrievalOutcome:
    if ctx is None:
        from local_rag.core.active_context import get_active_context
        ctx = get_active_context()
    reranker_impl = ctx.reranker
    cfg = ctx.config
    retrieval_cfg = cfg.retrieval
    total_start = time.perf_counter()
    threshold = retrieval_cfg.confidence_threshold
    used_rescue = False
    trace = TraceCollector()

    if not (query or "").strip():
        return _empty_outcome("no_match", "Query is empty.")

    if not vectorstore.is_ready():
        raise KBNotReadyError("Knowledge base is not ready.")

    chunk_count = vectorstore.status().chunk_count
    if chunk_count == 0:
        raise EmptyKBError("Knowledge base is ready but empty.")

    bm25_stale = chunk_count > 0 and not vectorstore.bm25_index_loaded()
    skipped_large_corpus = _bm25_skipped_large_corpus()

    from local_rag.retrieval.adaptive_policy import (
        resolve_mode,
        should_apply_query_routing,
        should_classify_query_route,
        should_run_multi_hop,
        should_run_rescue,
    )
    from local_rag.retrieval.multi_hop import decompose_subqueries, merge_search_results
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
    multi_hop_subqueries = len(subqueries)
    ran_multi_hop = False

    trace.start("expand_query")
    expansion = vectorstore.expand_query_for_search(
        query,
        query_variants or None,
        mode=retrieval_cfg.query_variant_mode,
    )
    trace.end("expand_query", variant_count=len(expansion.search_variants))
    queries = expansion.search_variants
    retrieval_start = time.perf_counter()
    trace.start("hybrid_search")
    raw_results, diagnostics = vectorstore.search_with_diagnostics(
        queries,
        top_n=max_results,
        where=where,
        rrf_dense_weight=rrf_dense_weight,
        rrf_sparse_weight=rrf_sparse_weight,
    )
    retrieval_ms = (time.perf_counter() - retrieval_start) * 1000
    trace.end("hybrid_search", candidates=diagnostics.candidate_count)

    if should_run_multi_hop(
        retrieval_cfg.multi_hop_mode,
        subquery_count=multi_hop_subqueries,
        query=query,
    ):
        trace.start("multi_hop")
        hop_pools: list[list] = [raw_results]
        for subquery in subqueries:
            sub_expansion = vectorstore.expand_query_for_search(
                subquery,
                query_variants or None,
                mode=retrieval_cfg.query_variant_mode,
            )
            hop_start = time.perf_counter()
            sub_raw, sub_diag = vectorstore.search_with_diagnostics(
                sub_expansion.search_variants,
                top_n=max_results,
                where=where,
                rrf_dense_weight=rrf_dense_weight,
                rrf_sparse_weight=rrf_sparse_weight,
            )
            retrieval_ms += (time.perf_counter() - hop_start) * 1000
            hop_pools.append(sub_raw)
            diagnostics = sub_diag
        raw_results = merge_search_results(*hop_pools)
        trace.end("multi_hop", subquery_count=len(subqueries), merged_candidates=len(raw_results))
        ran_multi_hop = True

    rerank_start = time.perf_counter()
    trace.start("rerank")
    ranked, reranker_used = _rerank_with_fallback(
        reranker_impl,
        query=query,
        raw_results=raw_results,
        top_n=max_results,
        instruction=retrieval_cfg.rerank_instruction,
        rerank_query=expansion.rerank_query,
    )
    rerank_ms = (time.perf_counter() - rerank_start) * 1000
    trace.end("rerank", result_count=len(ranked))

    top_score = ranked[0].rerank_score if ranked else 0.0
    status, message = _resolve_retrieval_status(
        ranked,
        diagnostics,
        threshold,
        retrieval_cfg,
        reranker_used=reranker_used,
    )

    if (
        not ran_multi_hop
        and subqueries
        and should_run_multi_hop(
            retrieval_cfg.multi_hop_mode,
            subquery_count=multi_hop_subqueries,
            status=status,
            query=query,
        )
    ):
        trace.start("multi_hop")
        hop_pools: list[list] = [raw_results]
        for subquery in subqueries:
            sub_expansion = vectorstore.expand_query_for_search(
                subquery,
                query_variants or None,
                mode=retrieval_cfg.query_variant_mode,
            )
            hop_start = time.perf_counter()
            sub_raw, sub_diag = vectorstore.search_with_diagnostics(
                sub_expansion.search_variants,
                top_n=max_results,
                where=where,
                rrf_dense_weight=rrf_dense_weight,
                rrf_sparse_weight=rrf_sparse_weight,
            )
            retrieval_ms += (time.perf_counter() - hop_start) * 1000
            hop_pools.append(sub_raw)
            diagnostics = sub_diag
        raw_results = merge_search_results(*hop_pools)
        rerank_start = time.perf_counter()
        ranked, reranker_used = _rerank_with_fallback(
            reranker_impl,
            query=query,
            raw_results=raw_results,
            top_n=max_results,
            instruction=retrieval_cfg.rerank_instruction,
            rerank_query=expansion.rerank_query,
        )
        rerank_ms += (time.perf_counter() - rerank_start) * 1000
        top_score = ranked[0].rerank_score if ranked else 0.0
        status, message = _resolve_retrieval_status(
            ranked,
            diagnostics,
            threshold,
            retrieval_cfg,
            reranker_used=reranker_used,
        )
        trace.end("multi_hop", subquery_count=len(subqueries), merged_candidates=len(raw_results))
        ran_multi_hop = True

    if should_run_rescue(
        retrieval_cfg.rescue_mode,
        status=status,
        top_score=top_score,
        threshold=threshold,
        confidence_margin=retrieval_cfg.confidence_margin,
        has_candidates=bool(ranked),
    ):
        rescue_mode = retrieval_cfg.rescue_variant_mode
        rescue_top_n = max_results * retrieval_cfg.rescue_topn_multiplier
        rescue_expansion = vectorstore.expand_query_for_search(
            query,
            query_variants or None,
            mode=rescue_mode,
        )
        rescue_queries = rescue_expansion.search_variants
        used_rescue = True

        retrieval_start = time.perf_counter()
        rescue_raw, rescue_diagnostics = vectorstore.search_with_diagnostics(
            rescue_queries,
            top_n=rescue_top_n,
            where=where,
            rrf_dense_weight=rrf_dense_weight,
            rrf_sparse_weight=rrf_sparse_weight,
        )
        retrieval_ms += (time.perf_counter() - retrieval_start) * 1000

        rerank_start = time.perf_counter()
        rescue_ranked, rescue_reranker_used = _rerank_with_fallback(
            reranker_impl,
            query=query,
            raw_results=rescue_raw,
            top_n=max_results,
            instruction=retrieval_cfg.rerank_instruction,
            rerank_query=rescue_expansion.rerank_query,
        )
        rerank_ms += (time.perf_counter() - rerank_start) * 1000

        diagnostics = rescue_diagnostics
        ranked = rescue_ranked
        reranker_used = rescue_reranker_used
        top_score = ranked[0].rerank_score if ranked else 0.0
        status, message = _resolve_retrieval_status(
            ranked,
            diagnostics,
            threshold,
            retrieval_cfg,
            rescue=True,
            reranker_used=reranker_used,
        )

    from local_rag.security.document_acl import filter_results_by_document_acl

    pre_acl_count = len(ranked)
    ranked = filter_results_by_document_acl(ranked)
    acl_filtered_count = pre_acl_count - len(ranked)
    if acl_filtered_count > 0 and not ranked:
        status = "no_match"
        message = "No authorized results matched your query."
    elif ranked:
        top_score = ranked[0].rerank_score

    if status == "no_match":
        _log_no_match_forensics(
            query=query,
            message=message,
            ranked=ranked,
            diagnostics=diagnostics,
            threshold=threshold,
            retrieval_cfg=retrieval_cfg,
        )
    total_ms = (time.perf_counter() - total_start) * 1000
    from local_rag.telemetry.usage import snapshot_usage

    usage = snapshot_usage()
    metadata = RetrievalMetadata(
        variant_count=diagnostics.variant_count,
        variant_failures=diagnostics.variant_failures,
        candidate_count=diagnostics.candidate_count,
        rerank_count=len(ranked),
        source_count=len({result.source for result in ranked}),
        retrieval_ms=round(retrieval_ms, 2),
        rerank_ms=round(rerank_ms, 2),
        total_ms=round(total_ms, 2),
        top_score=round(top_score, 4),
        used_rescue=used_rescue,
        bm25_stale=bm25_stale,
        skipped_large_corpus=skipped_large_corpus,
        confidence_threshold=round(threshold, 4),
        confidence_margin=round(retrieval_cfg.confidence_margin, 4),
        embed_tokens=usage.embed_tokens,
        rerank_tokens=usage.rerank_tokens,
        llm_input_tokens=usage.llm_input_tokens,
        llm_output_tokens=usage.llm_output_tokens,
        acl_filtered_count=acl_filtered_count,
        query_route=query_route,
        multi_hop_subqueries=multi_hop_subqueries,
        query_routing_mode=retrieval_cfg.query_routing_mode,
        multi_hop_mode=retrieval_cfg.multi_hop_mode,
        rescue_mode=retrieval_cfg.rescue_mode,
        no_match_forensics_mode=retrieval_cfg.no_match_forensics_mode,
    )
    sanitize_retrieval_documents(ranked)
    from local_rag.telemetry.metrics import record_retrieval

    record_retrieval(status=status, latency_seconds=total_ms / 1000.0)
    spans = trace.spans()
    from local_rag.telemetry.trace_export import export_trace_spans

    export_trace_spans(spans)
    return RetrievalOutcome(
        status=status,
        message=message,
        results=ranked,
        metadata=metadata,
        traces=spans,
    )
