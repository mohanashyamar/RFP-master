"""Golden Dataset evaluation runner with IR, faithfulness, latency, and regression metrics."""

from __future__ import annotations

import math
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from local_rag.eval.faithfulness import evaluate_faithfulness
from local_rag.eval.golden_store import get_dataset, get_latest_run_for_dataset, save_run

SearchFn = Callable[[str, int], Sequence[dict[str, Any]]]
AnswerFn = Callable[[str, Sequence[dict[str, Any]]], str]


def _normalize_source_name(source: str) -> str:
    raw = str(source or "").strip().lower().replace("\\", "/")
    if not raw:
        return ""
    return Path(raw).name or raw


def _source_matches(retrieved: str, expected: str) -> bool:
    r_full = str(retrieved or "").strip().lower().replace("\\", "/")
    e_full = str(expected or "").strip().lower().replace("\\", "/")
    if not r_full or not e_full:
        return False
    r_base = _normalize_source_name(r_full)
    e_base = _normalize_source_name(e_full)
    return r_full == e_full or r_base == e_base or e_base in r_full or r_base in e_full


def _compute_ir_metrics(
    retrieved_sources: Sequence[str],
    expected_sources: Sequence[str],
    *,
    top_k: int,
) -> tuple[float, float, float, float, list[str]]:
    """Return (hit_at_k, recall_at_k, mrr, ndcg_at_k, matched_sources)."""
    top_retrieved = list(retrieved_sources[:top_k])
    expected = [s for s in expected_sources if str(s).strip()]

    if not expected:
        has_any = 1.0 if top_retrieved else 0.0
        return has_any, has_any, has_any, has_any, []

    matched_expected: list[str] = []
    for exp in expected:
        if any(_source_matches(ret, exp) for ret in top_retrieved):
            matched_expected.append(exp)

    hit_at_k = 1.0 if matched_expected else 0.0
    recall_at_k = len(matched_expected) / len(expected)

    # First relevant rank for MRR (1-indexed)
    mrr = 0.0
    for idx, ret in enumerate(top_retrieved, start=1):
        if any(_source_matches(ret, exp) for exp in expected):
            mrr = 1.0 / idx
            break

    # Binary nDCG@k counting each expected source at most once (at its highest rank)
    seen_expected: set[int] = set()
    dcg = 0.0
    for idx, ret in enumerate(top_retrieved, start=1):
        hit_exp_idx = next(
            (ei for ei, exp in enumerate(expected) if ei not in seen_expected and _source_matches(ret, exp)),
            None,
        )
        if hit_exp_idx is not None:
            seen_expected.add(hit_exp_idx)
            dcg += 1.0 / math.log2(idx + 1)

    ideal_hits = min(len(expected), top_k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    ndcg_at_k = (dcg / idcg) if idcg > 0 else 0.0

    return hit_at_k, recall_at_k, mrr, ndcg_at_k, matched_expected


def _compute_citation_precision(
    retrieved_sources: Sequence[str],
    expected_sources: Sequence[str],
    faithfulness_dict: dict[str, Any],
    *,
    top_k: int,
) -> float:
    top_retrieved = [s for s in retrieved_sources[:top_k] if str(s).strip()]
    if not top_retrieved:
        return 0.0
    unique_retrieved = list(dict.fromkeys(_normalize_source_name(s) for s in top_retrieved))
    expected = [s for s in expected_sources if str(s).strip()]
    if expected:
        relevant = sum(
            1 for ret in unique_retrieved if any(_source_matches(ret, exp) for exp in expected)
        )
        return relevant / len(unique_retrieved)
    claims = faithfulness_dict.get("claims") or []
    supported_sources = {
        _normalize_source_name(str(c.get("evidence_source") or ""))
        for c in claims
        if c.get("verdict") in {"supported", "partially_supported"} and c.get("evidence_source")
    }
    if not supported_sources:
        return 0.0
    relevant = sum(1 for ret in unique_retrieved if ret in supported_sources)
    return relevant / len(unique_retrieved)


def _token_f1(reference: str, candidate: str) -> float:
    from local_rag.eval.faithfulness import _content_tokens, _stem

    ref_tokens = [_stem(t) for t in _content_tokens(reference)]
    cand_tokens = [_stem(t) for t in _content_tokens(candidate)]
    if not ref_tokens or not cand_tokens:
        return 0.0
    ref_set = set(ref_tokens)
    cand_set = set(cand_tokens)
    overlap = len(ref_set & cand_set)
    if overlap == 0:
        return 0.0
    prec = overlap / len(cand_set)
    rec = overlap / len(ref_set)
    return (2.0 * prec * rec) / (prec + rec)


def _compute_answer_relevance(question: str, expected_answer: str, answer: str) -> float:
    if not answer or not answer.strip():
        return 0.0
    if expected_answer and expected_answer.strip():
        return _token_f1(expected_answer, answer)
    # Fallback when no gold expected_answer is provided: question-to-answer overlap
    return _token_f1(question, answer)


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    if lo == hi:
        return ordered[lo]
    weight = rank - lo
    return ordered[lo] * (1.0 - weight) + ordered[hi] * weight


def _default_project_search(project_id: str) -> SearchFn:
    from api.models import SearchRequest
    from api.services.project_search import run_project_search

    def _search(question: str, top_k: int) -> list[dict[str, Any]]:
        payload = run_project_search(
            project_id,
            SearchRequest(query=question, max_results=top_k),
        )
        rows = payload.get("results")
        return list(rows) if isinstance(rows, list) else []

    return _search


def _default_answer_synthesizer() -> AnswerFn:
    from local_rag.generation.extractive import synthesize_extractive_answer
    from local_rag.index.types import SearchResult

    def _synthesize(question: str, passages: Sequence[dict[str, Any]]) -> str:
        if not passages:
            return "Information not found in knowledge base."
        search_results = [
            SearchResult(
                document=str(p.get("document") or ""),
                source=str(p.get("source") or "unknown"),
                doc_type=str(p.get("doc_type") or p.get("type") or "unknown"),
                page=p.get("page") if p.get("page") is not None else "",
                vector_score=float(p.get("vector_score") or 0.0),
                rerank_score=float(p.get("rerank_score") or p.get("score") or 0.0),
                chunk_id=str(p.get("id") or p.get("chunk_id") or ""),
            )
            for p in passages
        ]
        return synthesize_extractive_answer(question, search_results)

    return _synthesize


def _compute_regression_delta(
    current_metrics: dict[str, float],
    previous_run: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if previous_run is None:
        return None
    prev_m = previous_run.get("metrics") or {}
    recall_delta = round(current_metrics["recall_at_k"] - float(prev_m.get("recall_at_k", 0.0)), 4)
    mrr_delta = round(current_metrics["mrr"] - float(prev_m.get("mrr", 0.0)), 4)
    ndcg_delta = round(current_metrics["ndcg_at_k"] - float(prev_m.get("ndcg_at_k", 0.0)), 4)
    hit_delta = round(current_metrics["hit_at_k"] - float(prev_m.get("hit_at_k", 0.0)), 4)
    faith_delta = round(
        current_metrics["faithfulness_score"] - float(prev_m.get("faithfulness_score", 0.0)), 4
    )
    p95_delta = round(
        current_metrics["latency_p95_ms"] - float(prev_m.get("latency_p95_ms", 0.0)), 2
    )
    regressed = recall_delta < -0.05 or faith_delta < -0.05
    return {
        "previous_run_id": str(previous_run["run_id"]),
        "hit_at_k_delta": hit_delta,
        "recall_at_k_delta": recall_delta,
        "mrr_delta": mrr_delta,
        "ndcg_at_k_delta": ndcg_delta,
        "faithfulness_delta": faith_delta,
        "latency_p95_ms_delta": p95_delta,
        "regressed": regressed,
    }


def run_golden_evaluation(
    *,
    org_id: str,
    project_id: str,
    dataset_id: str,
    top_k: int = 5,
    synthesize_answers: bool = True,
    min_recall: float = 0.5,
    min_faithfulness: float = 0.6,
    created_by: str = "",
    search_fn: SearchFn | None = None,
    answer_fn: AnswerFn | None = None,
) -> dict[str, Any]:
    """Execute all items in a golden dataset against the real project retrieval pipeline."""
    dataset = get_dataset(org_id=org_id, project_id=project_id, dataset_id=dataset_id)
    if dataset is None:
        raise KeyError(f"Golden dataset '{dataset_id}' not found.")
    items = dataset.get("items") or []
    if not items:
        raise ValueError("Golden dataset has no Q&A items to evaluate.")

    previous_run = get_latest_run_for_dataset(
        org_id=org_id,
        project_id=project_id,
        dataset_id=dataset_id,
    )

    effective_search = search_fn or _default_project_search(project_id)
    effective_answer = answer_fn or _default_answer_synthesizer()

    item_diagnostics: list[dict[str, Any]] = []
    latencies: list[float] = []

    for item in items:
        question = str(item["question"])
        expected_sources = list(item.get("expected_sources") or [])
        expected_answer = str(item.get("expected_answer") or "")

        t0 = time.perf_counter()
        passages = list(effective_search(question, top_k))
        answer_text = effective_answer(question, passages) if synthesize_answers else ""
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        latencies.append(latency_ms)

        retrieved_sources = [str(p.get("source") or "") for p in passages if p.get("source")]
        hit_at_k, recall_at_k, mrr, ndcg_at_k, matched_sources = _compute_ir_metrics(
            retrieved_sources,
            expected_sources,
            top_k=top_k,
        )

        faith_report = evaluate_faithfulness(answer_text, passages) if synthesize_answers else None
        faith_dict = faith_report.to_dict() if faith_report is not None else {
            "score": 1.0 if passages else 0.0,
            "hallucination_risk": "low" if passages else "high",
            "abstention_recommended": not bool(passages),
            "backend": "retrieval_only",
            "claims": [],
        }
        faith_score = float(faith_dict["score"])
        cit_prec = _compute_citation_precision(
            retrieved_sources, expected_sources, faith_dict, top_k=top_k
        )
        ans_rel = (
            _compute_answer_relevance(question, expected_answer, answer_text)
            if synthesize_answers
            else 0.0
        )

        item_passed = recall_at_k >= min_recall and (
            (not synthesize_answers) or faith_score >= min_faithfulness
        )
        item_diagnostics.append(
            {
                "item_id": str(item["item_id"]),
                "question": question,
                "expected_sources": expected_sources,
                "retrieved_sources": retrieved_sources[:top_k],
                "matched_sources": matched_sources,
                "hit_at_k": round(hit_at_k, 4),
                "recall_at_k": round(recall_at_k, 4),
                "mrr": round(mrr, 4),
                "ndcg_at_k": round(ndcg_at_k, 4),
                "faithfulness": faith_dict,
                "citation_precision": round(cit_prec, 4),
                "answer_relevance": round(ans_rel, 4),
                "synthesized_answer": answer_text,
                "passed": item_passed,
                "latency_ms": latency_ms,
            }
        )

    n = len(item_diagnostics)
    metrics = {
        "hit_at_k": round(sum(d["hit_at_k"] for d in item_diagnostics) / n, 4),
        "recall_at_k": round(sum(d["recall_at_k"] for d in item_diagnostics) / n, 4),
        "mrr": round(sum(d["mrr"] for d in item_diagnostics) / n, 4),
        "ndcg_at_k": round(sum(d["ndcg_at_k"] for d in item_diagnostics) / n, 4),
        "faithfulness_score": round(
            sum(float(d["faithfulness"]["score"]) for d in item_diagnostics) / n, 4
        ),
        "citation_precision": round(sum(d["citation_precision"] for d in item_diagnostics) / n, 4),
        "answer_relevance": round(sum(d["answer_relevance"] for d in item_diagnostics) / n, 4),
        "pass_rate": round(sum(1 for d in item_diagnostics if d["passed"]) / n, 4),
        "latency_p50_ms": round(_percentile(latencies, 50.0), 2),
        "latency_p95_ms": round(_percentile(latencies, 95.0), 2),
    }

    gate_passed = (
        metrics["recall_at_k"] >= min_recall
        and ((not synthesize_answers) or metrics["faithfulness_score"] >= min_faithfulness)
    )
    gate = {
        "min_recall": min_recall,
        "min_faithfulness": min_faithfulness,
        "passed": gate_passed,
    }
    regression_delta = _compute_regression_delta(metrics, previous_run)

    run_record = {
        "run_id": f"grun_{uuid.uuid4().hex[:16]}",
        "dataset_id": dataset_id,
        "org_id": org_id,
        "project_id": project_id,
        "status": "completed",
        "top_k": top_k,
        "item_count": n,
        "metrics": metrics,
        "gate": gate,
        "regression_delta": regression_delta,
        "items": item_diagnostics,
        "created_by": created_by,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    return save_run(org_id=org_id, project_id=project_id, run=run_record)
