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
        if key in {"$and", "$or"}:
            continue
        if not isinstance(predicate, dict):
            raise ValueError(f"Unsupported filter predicate for field {key!r}")
        if "$eq" in predicate:
            conditions.append(
                models.FieldCondition(key=key, match=models.MatchValue(value=predicate["$eq"]))
            )
        elif "$contains" in predicate:
            # MatchValue matches a scalar or any member of a list payload.
            # MatchText needs a full-text index this project does not create.
            conditions.append(
                models.FieldCondition(
                    key=key,
                    match=models.MatchValue(value=predicate["$contains"]),
                )
            )
        elif "$in" in predicate:
            values = predicate.get("$in") or []
            conditions.append(
                models.FieldCondition(key=key, match=models.MatchAny(any=values))
            )
        else:
            raise ValueError(f"Unsupported filter operator for field {key!r}: {sorted(predicate)}")
    return conditions
