"""IR metrics used by the retrieval benchmark (binary or graded qrels)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


def _gain(rel: float) -> float:
    return (2.0 ** float(rel)) - 1.0


def recall_at_k(ranked_ids: Sequence[str], relevant: Mapping[str, float], k: int) -> float:
    """Fraction of relevant documents found in the top-k ranked ids."""
    gold = {doc_id for doc_id, rel in relevant.items() if float(rel) > 0.0}
    if not gold or k <= 0:
        return 0.0
    hits = sum(1 for doc_id in ranked_ids[:k] if doc_id in gold)
    return hits / len(gold)


def reciprocal_rank_at_k(ranked_ids: Sequence[str], relevant: Mapping[str, float], k: int) -> float:
    """Reciprocal rank of the first relevant document in the top-k, else 0."""
    gold = {doc_id for doc_id, rel in relevant.items() if float(rel) > 0.0}
    if not gold or k <= 0:
        return 0.0
    for index, doc_id in enumerate(ranked_ids[:k], start=1):
        if doc_id in gold:
            return 1.0 / index
    return 0.0


def ndcg_at_k(ranked_ids: Sequence[str], relevant: Mapping[str, float], k: int) -> float:
    """Normalized discounted cumulative gain at k with graded gains 2^rel - 1."""
    if k <= 0:
        return 0.0
    dcg = 0.0
    for index, doc_id in enumerate(ranked_ids[:k], start=1):
        rel = float(relevant.get(doc_id, 0.0))
        if rel > 0.0:
            dcg += _gain(rel) / math.log2(index + 1)
    ideal = sorted((float(rel) for rel in relevant.values() if float(rel) > 0.0), reverse=True)
    idcg = 0.0
    for index, rel in enumerate(ideal[:k], start=1):
        idcg += _gain(rel) / math.log2(index + 1)
    if idcg <= 0.0:
        return 0.0
    return dcg / idcg


def percentile(values: Sequence[float], pct: float) -> float:
    """Nearest-rank percentile. ``pct`` is in 0..100."""
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if pct <= 0:
        return ordered[0]
    if pct >= 100:
        return ordered[-1]
    rank = max(1, math.ceil((pct / 100.0) * len(ordered)))
    return ordered[min(len(ordered), rank) - 1]


def collapse_to_docs(ranked_doc_ids: Sequence[str]) -> list[str]:
    """Keep first occurrence of each document id (chunk hits → document ranking)."""
    seen: set[str] = set()
    out: list[str] = []
    for doc_id in ranked_doc_ids:
        if not doc_id or doc_id in seen:
            continue
        seen.add(doc_id)
        out.append(doc_id)
    return out


def evaluate_run(
    run: Mapping[str, Sequence[str]],
    qrels: Mapping[str, Mapping[str, float]],
    *,
    ks: Sequence[int] = (5, 10),
) -> dict[str, float]:
    """Macro-average Recall@k, MRR@10, and nDCG@10 over queries that have qrels."""
    query_ids = [qid for qid in qrels if qid in run]
    if not query_ids:
        return {
            "queries": 0.0,
            "recall_at_5": 0.0,
            "recall_at_10": 0.0,
            "mrr_at_10": 0.0,
            "ndcg_at_10": 0.0,
        }
    totals = {f"recall_at_{k}": 0.0 for k in ks}
    mrr = 0.0
    ndcg = 0.0
    for qid in query_ids:
        ranked = collapse_to_docs(run[qid])
        relevant = qrels[qid]
        for k in ks:
            totals[f"recall_at_{k}"] += recall_at_k(ranked, relevant, k)
        mrr += reciprocal_rank_at_k(ranked, relevant, 10)
        ndcg += ndcg_at_k(ranked, relevant, 10)
    n = float(len(query_ids))
    out = {key: value / n for key, value in totals.items()}
    out["mrr_at_10"] = mrr / n
    out["ndcg_at_10"] = ndcg / n
    out["queries"] = n
    return out
