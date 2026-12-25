"""Clause builders for Qdrant index filter translation."""

from __future__ import annotations

from typing import Any

from local_rag.index.vector_validation import validate_filter_key, validate_in_values

_KNOWN_OPS = frozenset({"$eq", "$contains", "$in"})


def build_logical_filter(
    clause: dict[str, Any],
    *,
    op_key: str,
    attr: str,
    models: Any,
    build_filter,
) -> Any:
    raw_items = clause.get(op_key)
    if raw_items is None:
        return None
    if not isinstance(raw_items, list):
        raise ValueError(f"Logical operator {op_key!r} requires a list of filter clauses")
    parts = []
    for item in raw_items:
        if not isinstance(item, dict):
            raise ValueError(f"Logical operator {op_key!r} contains non-dict clause: {item!r}")
        built = build_filter(item, models)
        if built is not None:
            parts.append(built)
    if not parts:
        return None
    return models.Filter(**{attr: parts})


def build_field_conditions(clause: dict[str, Any], models: Any) -> list[Any]:
    conditions = []
    for key, predicate in clause.items():
        if key in {"$and", "$or"}:
            continue
        safe_key = validate_filter_key(key)
        if not isinstance(predicate, dict) or not predicate:
            raise ValueError(f"Unsupported filter predicate for field {safe_key!r}")
        unknown = sorted(op for op in predicate if op not in _KNOWN_OPS)
        if unknown:
            raise ValueError(f"Unsupported filter operator for field {safe_key!r}: {unknown}")
        for op in sorted(predicate):
            if op == "$eq":
                conditions.append(
                    models.FieldCondition(key=safe_key, match=models.MatchValue(value=predicate["$eq"]))
                )
            elif op == "$contains":
                conditions.append(
                    models.FieldCondition(
                        key=safe_key,
                        match=models.MatchValue(value=predicate["$contains"]),
                    )
                )
            elif op == "$in":
                values = validate_in_values(predicate.get("$in"), field=safe_key, op="$in")
                conditions.append(
                    models.FieldCondition(key=safe_key, match=models.MatchAny(any=values))
                )
    return conditions
