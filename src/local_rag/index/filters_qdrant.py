"""Translate neutral index filters to Qdrant Filter models."""

from __future__ import annotations

from typing import Any

from local_rag.index.filters import IndexFilter
from local_rag.index.filters_qdrant_clause import build_field_conditions, build_logical_filter
from local_rag.index.vector_validation import MAX_FILTER_DEPTH


def translate_index_filter_to_qdrant(filters: IndexFilter) -> Any:
    if filters is None:
        return None
    if not isinstance(filters, dict):
        raise ValueError("Index filter must be a dict or None")
    try:
        from qdrant_client.http import models
    except ImportError as exc:
        raise RuntimeError("qdrant-client is required for Qdrant backend") from exc
    return _build_filter(filters, models, depth=0)


def _build_filter(clause: dict[str, Any], models: Any, *, depth: int = 0) -> Any:
    if depth > MAX_FILTER_DEPTH:
        raise ValueError(f"Filter nesting depth exceeds maximum ({MAX_FILTER_DEPTH})")
    must_parts: list[Any] = []
    if "$and" in clause:
        sub = build_logical_filter(
            clause,
            op_key="$and",
            attr="must",
            models=models,
            build_filter=lambda item, m: _build_filter(item, m, depth=depth + 1),
        )
        if sub is not None:
            must_parts.append(sub)
    if "$or" in clause:
        sub = build_logical_filter(
            clause,
            op_key="$or",
            attr="should",
            models=models,
            build_filter=lambda item, m: _build_filter(item, m, depth=depth + 1),
        )
        if sub is None:
            # Empty $or must fail closed (match nothing) instead of becoming unfiltered.
            return models.Filter(must=[models.HasIdCondition(has_id=[])])
        must_parts.append(sub)
    conditions = build_field_conditions(clause, models)
    if conditions:
        must_parts.extend(conditions)
    if not must_parts:
        return None
    if len(must_parts) == 1 and isinstance(must_parts[0], models.Filter):
        return must_parts[0]
    return models.Filter(must=must_parts)
