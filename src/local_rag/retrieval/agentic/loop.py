"""Bounded iterative multi-hop retrieval & self-correction loop."""

from __future__ import annotations

import time
from typing import Any, Sequence

from local_rag.core.context import RAGContext
from local_rag.eval.faithfulness import evaluate_faithfulness
from local_rag.generation.extractive import synthesize_extractive_answer
from local_rag.index.types import SearchResult
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.retrieval.agentic.planner import (
    extract_gap_followup_query,
    extract_key_terms,
    plan_agentic_queries,
)
from local_rag.retrieval.agentic.schemas import (
    AgenticRetrievalResult,
    AgenticStep,
    AgenticTrace,
    PlannedSubQuery,
    StepAction,
)
from local_rag.retrieval.agentic.tools import AgenticToolRegistry, SearchFn
from local_rag.security.request_principal import RequestPrincipal

DEFAULT_MAX_STEPS = 3
MAX_ALLOWED_STEPS = 4
DEFAULT_MAX_SUB_QUERIES = 5
DEFAULT_COVERAGE_THRESHOLD = 0.65
DEFAULT_TIMEOUT_SECONDS = 18.0


def _passage_key(hit: SearchResult) -> tuple[str, str]:
    source = str(hit.source or "").strip().lower()
    chunk_id = str(hit.chunk_id or "").strip()
    if chunk_id:
        return (source, chunk_id)
    snippet = " ".join((hit.document or "").split())[:140].lower()
    return (source, f"{hit.page}:{snippet}")


def _effective_score(hit: SearchResult) -> float:
    return float(hit.rerank_score if hit.rerank_score > 0 else hit.vector_score)


def merge_and_dedupe_passages(
    passage_lists: Sequence[Sequence[SearchResult]],
    *,
    max_results: int,
) -> list[SearchResult]:
    """Deduplicate by (doc_name, chunk_id) while preserving multi-hop diversity and bboxes."""
    best_by_key: dict[tuple[str, str], SearchResult] = {}
    ordered_pools: list[list[tuple[str, str]]] = []

    for pool in passage_lists:
        pool_keys: list[tuple[str, str]] = []
        for hit in pool:
            key = _passage_key(hit)
            existing = best_by_key.get(key)
            if existing is None or _effective_score(hit) > _effective_score(existing):
                # Preserve bboxes / section_heading if the other copy carried them
                if existing is not None:
                    if not hit.bboxes and existing.bboxes:
                        hit.bboxes = list(existing.bboxes)
                    if not hit.section_heading and existing.section_heading:
                        hit.section_heading = existing.section_heading
                best_by_key[key] = hit
            elif existing is not None:
                if not existing.bboxes and hit.bboxes:
                    existing.bboxes = list(hit.bboxes)
                if not existing.section_heading and hit.section_heading:
                    existing.section_heading = hit.section_heading
            pool_keys.append(key)
        ordered_pools.append(pool_keys)

    if not best_by_key:
        return []

    # Round-robin across hop pools so evidence from every hop survives truncation
    selected: list[SearchResult] = []
    emitted: set[tuple[str, str]] = set()
    max_pool_len = max((len(p) for p in ordered_pools), default=0)
    for idx in range(max_pool_len):
        for pool_keys in ordered_pools:
            if idx >= len(pool_keys):
                continue
            key = pool_keys[idx]
            if key in emitted:
                continue
            emitted.add(key)
            selected.append(best_by_key[key])
            if len(selected) >= max_results:
                return selected
    return selected


def compute_evidence_coverage(
    question: str,
    results: Sequence[SearchResult],
    *,
    planned_sub_queries: Sequence[PlannedSubQuery] = (),
) -> tuple[float, list[str]]:
    """Compute calibrated [0, 1] evidence coverage across question terms and planned hops."""
    if not results:
        return 0.0, extract_key_terms(question)

    corpus_lower = " ".join(
        f"{r.source} {r.section_heading} {r.document}" for r in results
    ).lower()

    q_terms = extract_key_terms(question)
    if not q_terms:
        return 1.0, []

    matched = [t for t in q_terms if t in corpus_lower]
    missing = [t for t in q_terms if t not in corpus_lower]
    term_recall = len(matched) / len(q_terms)

    # Check sub-query entity/term satisfaction (critical for 2-hop / comparative questions)
    sub_scores: list[float] = []
    for item in planned_sub_queries:
        if item.tool_name == "compare_entities":
            ent_a = str(item.params.get("entity_a") or "").lower()
            ent_b = str(item.params.get("entity_b") or "").lower()
            a_hit = 1.0 if (ent_a and ent_a in corpus_lower) else 0.0
            b_hit = 1.0 if (ent_b and ent_b in corpus_lower) else 0.0
            sub_scores.append((a_hit + b_hit) / 2.0)
        else:
            s_terms = extract_key_terms(item.query)
            if s_terms:
                sub_scores.append(sum(1 for t in s_terms if t in corpus_lower) / len(s_terms))

    if sub_scores:
        sub_avg = sum(sub_scores) / len(sub_scores)
        coverage = 0.55 * term_recall + 0.45 * sub_avg
    else:
        coverage = term_recall

    return max(0.0, min(1.0, coverage)), missing


def _action_for_tool(tool_name: str) -> StepAction:
    if tool_name == "compare_entities":
        return "compare"
    if tool_name == "fetch_document_section":
        return "drill_down"
    return "retrieve"


def _build_outcome(
    results: list[SearchResult],
    *,
    total_ms: float,
    subquery_count: int,
    candidate_count: int,
) -> RetrievalOutcome:
    sources = {r.source for r in results if r.source}
    top_score = max((_effective_score(r) for r in results), default=0.0)
    status = "ok" if results else "no_match"
    message = (
        f"Agentic multi-hop retrieval found {len(results)} passage(s) across {len(sources)} source(s)."
        if results
        else "No relevant content found in knowledge base."
    )
    meta = RetrievalMetadata(
        variant_count=max(1, subquery_count),
        variant_failures=0,
        candidate_count=candidate_count,
        rerank_count=len(results),
        source_count=len(sources),
        retrieval_ms=round(total_ms, 2),
        rerank_ms=0.0,
        total_ms=round(total_ms, 2),
        top_score=round(top_score, 4),
        used_rescue=False,
        multi_hop_subqueries=subquery_count,
        multi_hop_mode="agentic",
    )
    return RetrievalOutcome(status=status, message=message, results=results, metadata=meta)


def run_agentic_retrieval(
    *,
    question: str,
    org_id: str,
    project_id: str | None = None,
    max_results: int = 5,
    where: dict[str, Any] | None = None,
    principal: RequestPrincipal | None = None,
    rag_ctx: RAGContext | None = None,
    search_fn: SearchFn | None = None,
    max_steps: int = DEFAULT_MAX_STEPS,
    max_sub_queries: int = DEFAULT_MAX_SUB_QUERIES,
    coverage_threshold: float = DEFAULT_COVERAGE_THRESHOLD,
    timeout_s: float = DEFAULT_TIMEOUT_SECONDS,
    use_llm_planner: bool = True,
) -> AgenticRetrievalResult:
    """Execute bounded multi-hop retrieval with faithfulness-aware self-correction."""
    t_start = time.perf_counter()
    bounded_steps = max(1, min(int(max_steps), MAX_ALLOWED_STEPS))
    bounded_subs = max(1, min(int(max_sub_queries), DEFAULT_MAX_SUB_QUERIES))
    bounded_k = max(1, min(int(max_results), 20))
    bounded_timeout = max(1.0, min(float(timeout_s), 30.0))

    registry = AgenticToolRegistry(
        org_id=org_id,
        project_id=project_id,
        where=where,
        principal=principal,
        rag_ctx=rag_ctx,
        search_fn=search_fn,
    )

    # Step 0: Plan sub-queries
    plan_t0 = time.perf_counter()
    planned, planner_mode = plan_agentic_queries(
        question,
        max_sub_queries=bounded_subs,
        use_llm=use_llm_planner,
        org_id=org_id,
    )
    plan_ms = (time.perf_counter() - plan_t0) * 1000.0

    steps: list[AgenticStep] = [
        AgenticStep(
            step_index=1,
            action="plan",
            query=question,
            tool_name="planner",
            hits_count=len(planned),
            coverage_score=0.0,
            duration_ms=plan_ms,
            rationale=f"Planned {len(planned)} retrieval hop(s) via {planner_mode}.",
        )
    ]

    pools: list[list[SearchResult]] = []
    previous_queries: set[str] = set()
    executed_hops = 0
    total_candidates = 0

    # Reserve 1 step for potential self-correction when bounded_steps >= 2
    initial_hop_budget = max(1, bounded_steps - 1) if bounded_steps >= 2 and len(planned) > 1 else bounded_steps
    for item in planned[:initial_hop_budget]:
        if (time.perf_counter() - t_start) >= bounded_timeout:
            break
        hop_t0 = time.perf_counter()
        hits = registry.execute(
            item.tool_name,
            query=item.query,
            params=item.params,
            top_k=bounded_k,
        )
        hop_ms = (time.perf_counter() - hop_t0) * 1000.0
        previous_queries.add(item.query.lower())
        pools.append(hits)
        total_candidates += len(hits)
        executed_hops += 1

        merged_so_far = merge_and_dedupe_passages(pools, max_results=bounded_k)
        cov_so_far, _ = compute_evidence_coverage(
            question, merged_so_far, planned_sub_queries=planned
        )
        steps.append(
            AgenticStep(
                step_index=len(steps) + 1,
                action=_action_for_tool(item.tool_name),
                query=item.query,
                tool_name=item.tool_name,
                hits_count=len(hits),
                coverage_score=cov_so_far,
                duration_ms=hop_ms,
                rationale=item.rationale,
                sources=sorted({h.source for h in hits if h.source}),
            )
        )

    merged = merge_and_dedupe_passages(pools, max_results=bounded_k)
    initial_coverage, _missing = compute_evidence_coverage(
        question, merged, planned_sub_queries=planned
    )

    # Evaluate provisional faithfulness (reusing Wave 3's calibrated verifier)
    eval_t0 = time.perf_counter()
    provisional_answer = synthesize_extractive_answer(question, merged) if merged else ""
    faith_report = evaluate_faithfulness(provisional_answer, merged)
    faith_score = float(faith_report.score) if merged else 0.0
    unsupported_claims = [
        c.text for c in faith_report.claims if c.verdict == "unsupported"
    ]
    eval_ms = (time.perf_counter() - eval_t0) * 1000.0
    combined_quality = min(initial_coverage, faith_score) if merged else 0.0

    steps.append(
        AgenticStep(
            step_index=len(steps) + 1,
            action="evaluate",
            query=question,
            tool_name="evaluator",
            hits_count=len(merged),
            coverage_score=initial_coverage,
            duration_ms=eval_ms,
            rationale=(
                f"Evidence coverage={initial_coverage:.2f}, "
                f"faithfulness={faith_score:.2f} (threshold={coverage_threshold:.2f})."
            ),
            sources=sorted({h.source for h in merged if h.source}),
        )
    )

    # Iterative self-correction when coverage or faithfulness is below threshold
    self_corrected = False
    final_coverage = initial_coverage
    while (
        combined_quality < coverage_threshold
        and executed_hops < bounded_steps
        and (time.perf_counter() - t_start) < bounded_timeout
    ):
        followup_q, tool_name, params, rationale = extract_gap_followup_query(
            question,
            merged,
            previous_queries=previous_queries,
            unsupported_claims=unsupported_claims,
        )
        if not followup_q:
            # Also execute any remaining planned hops that were held back for budget
            remaining = [p for p in planned if p.query.lower() not in previous_queries]
            if not remaining:
                break
            nxt = remaining[0]
            followup_q, tool_name, params, rationale = (
                nxt.query,
                nxt.tool_name,
                nxt.params,
                f"Self-correction executing deferred hop: {nxt.rationale}",
            )

        previous_queries.add(followup_q.lower())
        corr_t0 = time.perf_counter()
        corr_hits = registry.execute(
            tool_name,
            query=followup_q,
            params=params,
            top_k=bounded_k,
        )
        corr_ms = (time.perf_counter() - corr_t0) * 1000.0
        executed_hops += 1
        self_corrected = True
        pools.append(corr_hits)
        total_candidates += len(corr_hits)

        merged = merge_and_dedupe_passages(pools, max_results=bounded_k)
        final_coverage, _ = compute_evidence_coverage(
            question, merged, planned_sub_queries=planned
        )
        provisional_answer = synthesize_extractive_answer(question, merged) if merged else ""
        faith_report = evaluate_faithfulness(provisional_answer, merged)
        faith_score = float(faith_report.score) if merged else 0.0
        unsupported_claims = [
            c.text for c in faith_report.claims if c.verdict == "unsupported"
        ]
        combined_quality = min(final_coverage, faith_score) if merged else 0.0

        steps.append(
            AgenticStep(
                step_index=len(steps) + 1,
                action="self_correct",
                query=followup_q,
                tool_name=tool_name,
                hits_count=len(corr_hits),
                coverage_score=final_coverage,
                duration_ms=corr_ms,
                rationale=rationale,
                sources=sorted({h.source for h in corr_hits if h.source}),
            )
        )

    total_ms = (time.perf_counter() - t_start) * 1000.0
    outcome = _build_outcome(
        merged,
        total_ms=total_ms,
        subquery_count=executed_hops,
        candidate_count=total_candidates,
    )
    trace = AgenticTrace(
        mode=planner_mode,
        steps=steps,
        self_corrected=self_corrected,
        total_steps=len(steps),
        total_duration_ms=total_ms,
        initial_coverage=initial_coverage,
        final_coverage=final_coverage,
        sub_queries=[s.query for s in steps if s.action in {"retrieve", "compare", "drill_down", "self_correct"}],
    )
    return AgenticRetrievalResult(outcome=outcome, trace=trace)
