"""Retrieval evaluation metrics for gold-set regression checks."""

from __future__ import annotations

from local_rag.retrieval import RetrievalOutcome


def _combined_result_text(outcome: RetrievalOutcome, *, top_k: int) -> str:
    parts: list[str] = []
    for hit in outcome.results[:top_k]:
        parts.append(str(hit.document or ""))
        parts.append(str(hit.source or ""))
    return " ".join(parts).lower()


def row_passes(outcome: RetrievalOutcome, row: dict, *, top_k: int) -> bool:
    """Return True when gold expectations are met in the top-k results."""
    expected_sources = {str(s).lower() for s in row.get("expected_sources", []) if s}
    if expected_sources:
        found = {str(r.source).lower() for r in outcome.results[:top_k]}
        if not (expected_sources & found):
            return False
    expected_sheet = str(row.get("expected_sheet") or "").strip()
    if expected_sheet:
        haystack = _combined_result_text(outcome, top_k=top_k)
        if expected_sheet.lower() not in haystack:
            return False
    for substring in row.get("expected_substrings") or []:
        text = str(substring or "").strip()
        if not text:
            continue
        if text.lower() not in _combined_result_text(outcome, top_k=top_k):
            return False
    if not expected_sources and not expected_sheet and not row.get("expected_substrings"):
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
