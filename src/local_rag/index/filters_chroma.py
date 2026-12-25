"""Translate neutral index filters to ChromaDB where clauses."""

from __future__ import annotations

from typing import Any

from local_rag.index.filters import IndexFilter
from local_rag.index.vector_validation import MAX_FILTER_DEPTH, validate_filter_key

_ALLOWED_OPS = frozenset({"$eq", "$in", "$contains"})


def _validate_chroma_clause(clause: dict[str, Any], *, depth: int) -> dict[str, Any]:
    if depth > MAX_FILTER_DEPTH:
        raise ValueError(f"Filter nesting depth exceeds maximum ({MAX_FILTER_DEPTH})")
    out: dict[str, Any] = {}
    for key, value in clause.items():
        if key in {"$and", "$or"}:
            if not isinstance(value, list):
                raise ValueError(f"Logical operator {key!r} requires a list")
            items: list[dict[str, Any]] = []
            for item in value:
                if not isinstance(item, dict):
                    raise ValueError(f"Logical operator {key!r} contains non-dict clause")
                items.append(_validate_chroma_clause(item, depth=depth + 1))
            out[key] = items
            continue
        safe_key = validate_filter_key(key)
        if not isinstance(value, dict) or not value:
            raise ValueError(f"Unsupported filter predicate for field {safe_key!r}")
        unknown = [op for op in value if op not in _ALLOWED_OPS]
        if unknown:
            raise ValueError(f"Unsupported filter operator for field {safe_key!r}: {sorted(unknown)}")
        out[safe_key] = dict(value)
    return out


def translate_index_filter_to_chroma(filters: IndexFilter) -> dict | None:
    """Validate and copy a neutral AST into a ChromaDB where clause."""
    if filters is None:
        return None
    if not isinstance(filters, dict):
        raise ValueError("Index filter must be a dict or None")
    return _validate_chroma_clause(filters, depth=0)
