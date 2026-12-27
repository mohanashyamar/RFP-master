"""
core/retrieval.py
-----------------
Shared adaptive retrieval orchestration for API and MCP callers.
"""

from __future__ import annotations

from dataclasses import dataclass, field, is_dataclass, replace

from local_rag import vectorstore
from local_rag.core.context import RAGContext
from local_rag.core.rag_config import RetrievalConfig
from local_rag.logger import log
from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError, RetrievalError
from local_rag.security.log_policy import format_query_for_log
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
        # Hybrid and vector scores are not on the reranker 0-1 scale, so the
        # 0.45 rerank threshold is not applied when the reranker did not run.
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
    out: list = []
    for hit in limited:
        score = getattr(hit, "vector_score", 0.0)
        if is_dataclass(hit):
            out.append(replace(hit, rerank_score=score))
        else:
            hit.rerank_score = score
            out.append(hit)
    return out


def _passes_confidence_gate(
    ranked: list,
    threshold: float,
    *,
    confidence_margin: float,
) -> bool:
    """Accept a reranked hit at the threshold, or below it when it leads #2 by the margin.

    The margin is intentional: clustered rerank scores can sit just under the
    threshold while the top hit is still clearly ahead of the next one.
    """
    if not ranked:
        return False
    top_score = ranked[0].rerank_score
    if top_score >= threshold:
        return True
    margin = confidence_margin
    min_floor = max(0.0, threshold * 0.5)
    if (
        margin > 0
        and top_score >= min_floor
        and len(ranked) >= 2
        and (top_score - ranked[1].rerank_score) >= margin
    ):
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
    from local_rag.retrieval.retrieval_execute_phases import execute_retrieval_pipeline

    return execute_retrieval_pipeline(
        query=query,
        max_results=max_results,
        where=where,
        query_variants=query_variants,
        ctx=ctx,
        empty_outcome=_empty_outcome,
        bm25_skipped_large_corpus=_bm25_skipped_large_corpus,
    )
