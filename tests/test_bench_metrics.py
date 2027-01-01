"""Metric math checked against hand-computed ranking values."""

from __future__ import annotations

import math

from local_rag.bench.metrics import (
    collapse_to_docs,
    evaluate_run,
    ndcg_at_k,
    percentile,
    recall_at_k,
    reciprocal_rank_at_k,
)


def test_recall_at_k_known_values() -> None:
    relevant = {"a": 1.0, "b": 1.0}
    assert recall_at_k(["a", "c", "b"], relevant, 1) == 0.5
    assert recall_at_k(["a", "c", "b"], relevant, 3) == 1.0
    assert recall_at_k(["x", "y"], relevant, 5) == 0.0
    assert recall_at_k(["a"], {}, 5) == 0.0


def test_mrr_at_10_known_values() -> None:
    relevant = {"gold": 1.0}
    assert reciprocal_rank_at_k(["gold", "x"], relevant, 10) == 1.0
    assert reciprocal_rank_at_k(["x", "gold"], relevant, 10) == 0.5
    assert reciprocal_rank_at_k(["x", "y", "z"], relevant, 10) == 0.0
    assert reciprocal_rank_at_k(["a"] * 10 + ["gold"], relevant, 10) == 0.0


def test_ndcg_at_10_perfect_and_second_rank() -> None:
    relevant = {"gold": 1.0}
    assert ndcg_at_k(["gold", "x"], relevant, 10) == 1.0
    expected = (1.0 / math.log2(3)) / 1.0
    assert abs(ndcg_at_k(["x", "gold"], relevant, 10) - expected) < 1e-12


def test_ndcg_graded_relevance() -> None:
    relevant = {"a": 2.0, "b": 1.0}
    ranked = ["b", "a"]
    dcg = ((2**1 - 1) / math.log2(2)) + ((2**2 - 1) / math.log2(3))
    idcg = ((2**2 - 1) / math.log2(2)) + ((2**1 - 1) / math.log2(3))
    assert abs(ndcg_at_k(ranked, relevant, 10) - (dcg / idcg)) < 1e-12


def test_evaluate_run_macro_average() -> None:
    qrels = {
        "q1": {"d1": 1.0},
        "q2": {"d2": 1.0, "d3": 1.0},
    }
    run = {
        "q1": ["d1", "x"],
        "q2": ["d2", "x", "d3"],
    }
    metrics = evaluate_run(run, qrels)
    assert metrics["queries"] == 2.0
    assert metrics["recall_at_5"] == 1.0
    assert metrics["mrr_at_10"] == 1.0
    assert metrics["ndcg_at_10"] > 0.9


def test_collapse_to_docs_keeps_first_rank() -> None:
    assert collapse_to_docs(["a", "a", "b", "", "b", "c"]) == ["a", "b", "c"]


def test_percentile_nearest_rank() -> None:
    values = [10.0, 20.0, 30.0, 40.0]
    assert percentile(values, 50) == 20.0
    assert percentile(values, 95) == 40.0
    assert percentile([], 50) == 0.0
