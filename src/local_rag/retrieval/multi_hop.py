"""Sub-question decomposition and result merging for multi-hop retrieval."""

from __future__ import annotations

import re
from typing import Any

from local_rag.index.fusion import result_fusion_key
from local_rag.index.types import SearchResult

_COMPOUND_AND = re.compile(r"\s+and\s+", re.I)
_SEMICOLON_SPLIT = re.compile(r";\s*")
_QUESTION_SPLIT = re.compile(r"\?\s+")


def _split_compound_query(text: str) -> list[str]:
    parts = [text]
    for pattern in (_COMPOUND_AND, _SEMICOLON_SPLIT, _QUESTION_SPLIT):
        next_parts: list[str] = []
        for part in parts:
            next_parts.extend(pattern.split(part))
        parts = next_parts
    return parts
_MIN_SUBQUERY_CHARS = 12


def decompose_subqueries(query: str, *, max_subqueries: int = 3) -> list[str]:
    """Split compound questions into follow-up sub-queries."""
    text = (query or "").strip()
    if not text or max_subqueries < 2:
        return []
    raw_parts = _split_compound_query(text)
    parts: list[str] = []
    for part in raw_parts:
        cleaned = part.strip(" ?.,;")
        if len(cleaned) >= _MIN_SUBQUERY_CHARS:
            parts.append(cleaned)
    if len(parts) < 2:
        return []
    return parts[:max_subqueries]


def merge_hop_diagnostics(primary: Any, hop: Any) -> Any:
    """Keep earlier hop health when a later subquery fails."""
    if hop is None:
        return primary
    if primary is None:
        return hop
    from local_rag.index.types import SearchDiagnostics

    return SearchDiagnostics(
        variant_count=int(primary.variant_count) + int(hop.variant_count),
        variant_failures=int(primary.variant_failures) + int(hop.variant_failures),
        candidate_count=max(int(primary.candidate_count), int(hop.candidate_count)),
        skipped_large_corpus=bool(
            getattr(primary, "skipped_large_corpus", False)
            or getattr(hop, "skipped_large_corpus", False)
        ),
    )


def merge_search_results(*result_lists: list[SearchResult]) -> list[SearchResult]:
    """Dedupe hits by fusion key, keeping the highest vector score per key."""
    best: dict[str, SearchResult] = {}
    for rows in result_lists:
        for hit in rows:
            key = result_fusion_key(hit)
            existing = best.get(key)
            if existing is None or hit.vector_score > existing.vector_score:
                best[key] = hit
    merged = list(best.values())
    merged.sort(key=lambda row: row.vector_score, reverse=True)
    return merged
