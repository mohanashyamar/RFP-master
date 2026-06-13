"""Qdrant clause helpers for index filter translation."""

from __future__ import annotations

from typing import Any


def build_logical_filter(
    clause: dict[str, Any],
    *,
    op_key: str,
    attr: str,
    models: Any,
    build_filter,
) -> Any:
    parts = [
        build_filter(item, models)
        for item in clause.get(op_key) or []
        if isinstance(item, dict)
    ]
    parts = [part for part in parts if part is not None]
    if not parts:
        return None
    return models.Filter(**{attr: parts})


def build_field_conditions(clause: dict[str, Any], models: Any) -> list[Any]:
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
    return conditions
