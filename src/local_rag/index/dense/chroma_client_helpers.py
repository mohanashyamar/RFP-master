"""Shared Chroma org resolution and filter helpers for dense store."""

from __future__ import annotations

from local_rag.index.filters import IndexFilter, org_id_from_index_filter


def resolve_chroma_org_id(
    *,
    org_id: str | None = None,
    filters: IndexFilter = None,
    operation: str = "chroma_dense_store",
) -> str:
    """Resolve tenant org_id from explicit arg, filter AST, or active request context."""
    from local_rag.index.engines._helpers import require_non_empty_org_id

    if org_id is not None:
        return require_non_empty_org_id((org_id or "").strip(), operation=operation)
    from_filter = org_id_from_index_filter(filters)
    if from_filter:
        return require_non_empty_org_id(from_filter, operation=operation)
    from local_rag.org.context import get_active_org_id

    return require_non_empty_org_id(get_active_org_id() or "", operation=operation)


def merge_org_chroma_where(
    org_id: str,
    filters: IndexFilter = None,
) -> dict:
    from local_rag.index.engines._helpers import merge_org_filter
    from local_rag.index.filters_chroma import translate_index_filter_to_chroma

    merged = merge_org_filter(org_id, dict(filters) if filters else {})
    translated = translate_index_filter_to_chroma(merged)
    return translated if translated else merge_org_filter(org_id, {})
