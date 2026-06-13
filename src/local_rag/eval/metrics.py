"""Retrieval evaluation metrics for gold-set regression checks."""

from __future__ import annotations

from local_rag.eval.metrics_checks import (
    has_gold_expectations,
    matches_expected_sheet,
    matches_expected_sources,
    matches_expected_substrings,
)
from local_rag.retrieval import RetrievalOutcome


def row_passes(outcome: RetrievalOutcome, row: dict, *, top_k: int) -> bool:
    """Return True when gold expectations are met in the top-k results."""
    source_match = matches_expected_sources(outcome, row, top_k=top_k)
    if source_match is False:
        return False
    sheet_match = matches_expected_sheet(outcome, row, top_k=top_k)
    if sheet_match is False:
        return False
    if not matches_expected_substrings(outcome, row, top_k=top_k):
        return False
    if not has_gold_expectations(row):
        return outcome.status == "ok" and bool(outcome.results)
    return True


def recall_at_k(rows: list[dict], outcomes: list[RetrievalOutcome], *, top_k: int) -> float:
    if not rows:
        return 0.0
    hits = sum(
        int(row_passes(outcome, row, top_k=top_k))
        for row, outcome in zip(rows, outcomes)
    )
    return hits / len(rows)
