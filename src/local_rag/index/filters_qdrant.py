"""Translate neutral index filters to Qdrant Filter models."""

from __future__ import annotations

from typing import Any

from local_rag.index.filters import IndexFilter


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
        parts = [_build_filter(item, models) for item in clause.get("$and") or [] if isinstance(item, dict)]
        parts = [part for part in parts if part is not None]
        if not parts:
            return None
        return models.Filter(must=parts)
    if "$or" in clause:
        parts = [_build_filter(item, models) for item in clause.get("$or") or [] if isinstance(item, dict)]
        parts = [part for part in parts if part is not None]
        if not parts:
            return None
        return models.Filter(should=parts)
    conditions = []
    for key, predicate in clause.items():
        if key in {"$and", "$or"} or not isinstance(predicate, dict):
            continue
        if "$eq" in predicate:
            conditions.append(
                models.FieldCondition(key=key, match=models.MatchValue(value=predicate["$eq"]))
            )
        elif "$contains" in predicate:
            conditions.append(
                models.FieldCondition(
                    key=key,
                    match=models.MatchText(text=str(predicate["$contains"])),
                )
            )
        elif "$in" in predicate:
            values = predicate.get("$in") or []
            conditions.append(
                models.FieldCondition(key=key, match=models.MatchAny(any=values))
            )
    if not conditions:
        return None
    if len(conditions) == 1:
        return models.Filter(must=conditions)
    return models.Filter(must=conditions)
