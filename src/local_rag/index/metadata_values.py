"""Distinct Chroma metadata values for API filter autocomplete."""

from __future__ import annotations

from typing import Any


def list_metadata_field_values(
    collection: Any,
    field: str,
    *,
    limit: int = 200,
) -> list[str]:
    """Return sorted unique string values for a metadata key in the active collection."""
    if not field or limit <= 0:
        return []
    try:
        rows = collection.get(include=["metadatas"])
    except Exception:
        return []
    metas = rows.get("metadatas") or []
    seen: set[str] = set()
    values: list[str] = []
    for meta in metas:
        if not isinstance(meta, dict):
            continue
        raw = meta.get(field)
        if raw is None:
            continue
        text = str(raw).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        values.append(text)
        if len(values) >= limit:
            break
    return sorted(values, key=str.lower)
