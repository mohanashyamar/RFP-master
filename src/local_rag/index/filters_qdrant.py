"""Translate neutral index filters to Qdrant Filter models."""

from __future__ import annotations

from typing import Any

from local_rag.index.filters import IndexFilter
from local_rag.index.filters_qdrant_clause import build_field_conditions, build_logical_filter


def translate_index_filter_to_qdrant(filters: IndexFilter) -> Any:
    if filters is None:
        return None
    try:
        from qdrant_client.http import models
    except ImportError as exc:
        raise RuntimeError("qdrant-client is required for Qdrant backend") from exc
    return _build_filter(filters, models)


def _build_filter(clause: dict[str, Any], models: Any) -> Any:
    if "$and" in clause:
        return build_logical_filter(
            clause, op_key="$and", attr="must", models=models, build_filter=_build_filter,
        )
    if "$or" in clause:
        return build_logical_filter(
            clause, op_key="$or", attr="should", models=models, build_filter=_build_filter,
        )
    conditions = build_field_conditions(clause, models)
    if not conditions:
        return None
    return models.Filter(must=conditions)
