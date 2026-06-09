"""Translate neutral index filters to ChromaDB where clauses."""

from __future__ import annotations

from local_rag.index.filters import IndexFilter


def translate_index_filter_to_chroma(filters: IndexFilter) -> dict | None:
    """Neutral AST is Chroma-shaped today; pass through after shallow copy."""
    if filters is None:
        return None
    return dict(filters)
