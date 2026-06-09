"""Sub-question decomposition and result merging for multi-hop retrieval."""

from __future__ import annotations

import re

from local_rag.index.fusion import result_fusion_key
from local_rag.index.types import SearchResult

_SPLIT_PATTERN = re.compile(r"\s+and\s+|\s*;\s*|\?\s+", re.I)
_MIN_SUBQUERY_CHARS = 12


def decompose_subqueries(query: str, *, max_subqueries: int = 3) -> list[str]:
    """Split compound questions into follow-up sub-queries."""
    text = (query or "").strip()
    if not text or max_subqueries < 2:
        return []
    raw_parts = _SPLIT_PATTERN.split(text)
    parts: list[str] = []
    for part in raw_parts:
        cleaned = part.strip(" ?.,;")
        if len(cleaned) >= _MIN_SUBQUERY_CHARS:
            parts.append(cleaned)
    if len(parts) < 2:
        return []
    return parts[:max_subqueries]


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
