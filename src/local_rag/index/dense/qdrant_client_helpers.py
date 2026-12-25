"""Shared Qdrant client factory and org resolution for dense store + engine."""

from __future__ import annotations

import os
import uuid
from typing import Any

from local_rag.index.filters import IndexFilter, org_id_from_index_filter

_PAYLOAD_INDEX_FIELDS = (
    "org_id",
    "project_id",
    "source",
    "type",
    "absent_in",
    "chunk_id",
)
_INDEXED_COLLECTIONS: set[str] = set()


def _qdrant_endpoint(client: Any) -> str:
    options = getattr(client, "init_options", None)
    if isinstance(options, dict):
        url = str(options.get("url") or "").strip()
        if url:
            return url
        host = str(options.get("host") or "").strip()
        if host:
            return f"{host}:{options.get('port') or ''}"
    inner = getattr(client, "_client", None)
    host = str(getattr(inner, "_host", "") or "").strip()
    if host:
        return f"{host}:{getattr(inner, '_port', '') or ''}"
    return f"client:{id(client)}"


def _qdrant_index_cache_key(client: Any, collection_name: str) -> str:
    return f"{_qdrant_endpoint(client)}|{collection_name}"


def ensure_qdrant_payload_indexes(client: Any, collection_name: str) -> None:
    """Create keyword payload indexes used by org and metadata filters."""
    name = (collection_name or "").strip()
    cache_key = _qdrant_index_cache_key(client, name)
    if not name or cache_key in _INDEXED_COLLECTIONS:
        return
    from qdrant_client.http import models

    for field in _PAYLOAD_INDEX_FIELDS:
        try:
            client.create_payload_index(
                collection_name=name,
                field_name=field,
                field_schema=models.PayloadSchemaType.KEYWORD,
            )
        except Exception as exc:
            message = str(exc).lower()
            if "already exists" in message or "already indexed" in message:
                continue
            raise
    _INDEXED_COLLECTIONS.add(cache_key)


def reset_qdrant_payload_index_cache() -> None:
    _INDEXED_COLLECTIONS.clear()


def qdrant_point_id(chunk_id: str) -> str:
    """Map a framework chunk id to a Qdrant point id (UUID string).

    Ingest ids are ``chunk_<uuid5 hex>``, which Qdrant rejects as a raw string.
    """
    text = str(chunk_id or "").strip()
    if not text:
        raise ValueError("chunk_id is required for Qdrant point id")
    raw = text[6:] if text.startswith("chunk_") else text
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, text))


def chunk_id_from_qdrant_payload(point_id: object, payload: dict[str, Any] | None) -> str:
    """Prefer the framework chunk id stored in the payload."""
    stored = (payload or {}).get("chunk_id")
    if stored is not None and str(stored).strip():
        return str(stored).strip()
    return str(point_id)


def qdrant_api_key(*, org_id: str | None = None) -> str | None:
    from local_rag.db.vector_db_catalog_resolve import resolve_qdrant_api_key_from_catalog

    catalog_key = resolve_qdrant_api_key_from_catalog(org_id)
    if catalog_key:
        return catalog_key
    key = os.getenv("QDRANT_API_KEY", "").strip()
    return key or None


def build_qdrant_client(*, url: str, org_id: str | None = None) -> Any:
    if not url:
        raise RuntimeError("QDRANT_URL is required for Qdrant backend")
    try:
        from qdrant_client import QdrantClient
    except ImportError as exc:
        raise RuntimeError("qdrant-client package is required for Qdrant backend") from exc
    api_key = qdrant_api_key(org_id=org_id)
    kwargs: dict[str, Any] = {"url": url, "timeout": 30.0}
    if api_key:
        kwargs["api_key"] = api_key
    return QdrantClient(**kwargs)


def resolve_qdrant_org_id(
    *,
    org_id: str | None = None,
    filters: IndexFilter = None,
    operation: str = "qdrant_dense_store",
) -> str:
    """Resolve tenant org_id from explicit arg, filter AST, or active request context."""
    from local_rag.index.engines._helpers import require_non_empty_org_id

    if org_id is not None:
        return require_non_empty_org_id((org_id or "").strip(), operation=operation)
    from_filter = org_id_from_index_filter(filters)
    if from_filter:
        return require_non_empty_org_id(from_filter, operation=operation)
    from local_rag.org.context import get_active_org_id

    return require_non_empty_org_id(get_active_org_id() or "", operation=operation)


def org_scroll_filter(org_id: str) -> Any:
    from local_rag.index.engines._helpers import merge_org_filter
    from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant

    return translate_index_filter_to_qdrant(merge_org_filter(org_id, {}))


def merge_org_into_qdrant_filter(
    org_id: str,
    filters: IndexFilter,
) -> Any:
    from local_rag.index.engines._helpers import merge_org_filter
    from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant

    merged = merge_org_filter(org_id, dict(filters) if filters else {})
    return translate_index_filter_to_qdrant(merged)
