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


def split_chroma_contains_filters(
    where: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    """Strip unsupported $contains predicates from a Chroma where clause for Python post-filtering."""
    if not where or not isinstance(where, dict):
        return where, []
    post_filters: list[tuple[str, str]] = []

    def _strip(node: dict[str, Any]) -> dict[str, Any] | None:
        if "$and" in node and isinstance(node["$and"], list):
            kept: list[dict[str, Any]] = []
            for child in node["$and"]:
                if isinstance(child, dict):
                    cleaned = _strip(child)
                    if cleaned:
                        kept.append(cleaned)
            if not kept:
                return None
            return kept[0] if len(kept) == 1 else {"$and": kept}
        if "$or" in node and isinstance(node["$or"], list):
            kept_or: list[dict[str, Any]] = []
            for child in node["$or"]:
                if isinstance(child, dict):
                    cleaned = _strip(child)
                    if cleaned:
                        kept_or.append(cleaned)
            if not kept_or:
                return None
            return kept_or[0] if len(kept_or) == 1 else {"$or": kept_or}
        out: dict[str, Any] = {}
        for field, pred in node.items():
            if isinstance(pred, dict) and "$contains" in pred:
                needle = str(pred["$contains"] or "").strip()
                if needle:
                    post_filters.append((str(field), needle))
                rest = {k: v for k, v in pred.items() if k != "$contains"}
                if rest:
                    out[field] = rest
            else:
                out[field] = pred
        return out or None

    return _strip(where), post_filters


def matches_contains_post_filters(meta: dict[str, Any], post_filters: list[tuple[str, str]]) -> bool:
    for field, needle in post_filters:
        raw = str((meta or {}).get(field, "") or "")
        if needle not in raw:
            return False
    return True
