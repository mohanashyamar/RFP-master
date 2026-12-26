"""Translate neutral index filters to ChromaDB where clauses."""

from __future__ import annotations

from typing import Any

from local_rag.index.filters import IndexFilter
from local_rag.index.vector_validation import MAX_FILTER_DEPTH, validate_filter_key

_ALLOWED_OPS = frozenset({"$eq", "$in", "$contains"})
PostFilterItem = tuple[str, str] | dict[str, Any]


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


def _node_has_contains(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    for key, val in node.items():
        if key == "$contains":
            return True
        if key in {"$and", "$or"} and isinstance(val, list):
            if any(_node_has_contains(child) for child in val):
                return True
        elif isinstance(val, dict) and _node_has_contains(val):
            return True
    return False


def split_chroma_contains_filters(
    where: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, list[PostFilterItem]]:
    """Strip unsupported $contains predicates from a Chroma where clause for Python post-filtering.

    Preserves boolean semantics: if $contains appears anywhere inside an $or clause, the entire
    $or clause is moved to post_filters rather than hoisting $contains into a top-level AND.
    """
    if not where or not isinstance(where, dict):
        return where, []
    post_filters: list[PostFilterItem] = []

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
            if _node_has_contains(node):
                post_filters.append(dict(node))
                return None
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


def _value_matches_contains(raw_val: Any, needle: str) -> bool:
    needle_lower = needle.strip().lower()
    if not needle_lower:
        return True
    if isinstance(raw_val, list):
        return needle_lower in {str(item or "").strip().lower() for item in raw_val}
    haystack = str(raw_val or "")
    if "," in haystack:
        return needle_lower in {part.strip().lower() for part in haystack.split(",") if part.strip()}
    return haystack.strip().lower() == needle_lower


def _matches_post_clause(meta: dict[str, Any], clause: dict[str, Any]) -> bool:
    if "$and" in clause and isinstance(clause["$and"], list):
        return all(
            _matches_post_clause(meta, child)
            for child in clause["$and"]
            if isinstance(child, dict)
        )
    if "$or" in clause and isinstance(clause["$or"], list):
        children = [child for child in clause["$or"] if isinstance(child, dict)]
        return any(_matches_post_clause(meta, child) for child in children) if children else True
    for field, pred in clause.items():
        val = (meta or {}).get(field)
        if not isinstance(pred, dict):
            if val != pred:
                return False
            continue
        if "$eq" in pred:
            expected = pred["$eq"]
            if field == "type" and isinstance(val, str) and isinstance(expected, str):
                if val.strip().lower() != expected.strip().lower():
                    return False
            elif val != expected:
                return False
        if "$in" in pred:
            allowed = pred["$in"]
            if not isinstance(allowed, list) or val not in allowed:
                return False
        if "$contains" in pred:
            if not _value_matches_contains(val, str(pred["$contains"] or "")):
                return False
    return True


def matches_contains_post_filters(meta: dict[str, Any], post_filters: list[PostFilterItem]) -> bool:
    for item in post_filters:
        if isinstance(item, tuple):
            field, needle = item
            if not _value_matches_contains((meta or {}).get(field), needle):
                return False
        elif isinstance(item, dict):
            if not _matches_post_clause(meta or {}, item):
                return False
    return True
