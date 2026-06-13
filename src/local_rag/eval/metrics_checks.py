"""Gold-set expectation checks for retrieval evaluation."""

from __future__ import annotations

from local_rag.retrieval import RetrievalOutcome


def combined_result_text(outcome: RetrievalOutcome, *, top_k: int) -> str:
    parts: list[str] = []
    for hit in outcome.results[:top_k]:
        parts.append(str(hit.document or ""))
        parts.append(str(hit.source or ""))
    return " ".join(parts).lower()


def matches_expected_sources(outcome: RetrievalOutcome, row: dict, *, top_k: int) -> bool | None:
    expected_sources = {str(source).lower() for source in row.get("expected_sources", []) if source}
    if not expected_sources:
        return None
    found = {str(result.source).lower() for result in outcome.results[:top_k]}
    return bool(expected_sources & found)


def matches_expected_sheet(outcome: RetrievalOutcome, row: dict, *, top_k: int) -> bool | None:
    expected_sheet = str(row.get("expected_sheet") or "").strip()
    if not expected_sheet:
        return None
    return expected_sheet.lower() in combined_result_text(outcome, top_k=top_k)


def matches_expected_substrings(outcome: RetrievalOutcome, row: dict, *, top_k: int) -> bool:
    haystack = combined_result_text(outcome, top_k=top_k)
    for substring in row.get("expected_substrings") or []:
        text = str(substring or "").strip()
        if not text:
            continue
        if text.lower() not in haystack:
            return False
    return True


def has_gold_expectations(row: dict) -> bool:
    if row.get("expected_sources"):
        return True
    if str(row.get("expected_sheet") or "").strip():
        return True
    if row.get("expected_substrings"):
        return True
    return False
