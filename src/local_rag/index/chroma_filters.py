"""Build ChromaDB ``where`` clauses for retrieval (kernel; API passes string filters)."""

from __future__ import annotations

from typing import Any

from local_rag.index.filters import IndexFilter, build_index_filter
from local_rag.index.filters_chroma import translate_index_filter_to_chroma


def build_chroma_where(**kwargs: Any) -> dict | None:
    """Combine metadata filters; returns None when unrestricted."""
    ast = build_index_filter(**kwargs)
    return translate_index_filter_to_chroma(ast)


def index_filter_from_chroma_where(where: dict | None) -> IndexFilter:
    """Accept legacy Chroma where dicts as neutral filters."""
    if where is None:
        return None
    return dict(where)
