"""Resolve runtime vector DB catalog rows and connection settings."""

from __future__ import annotations

import os
from typing import Any

from local_rag.db.vector_db_catalog_store import (
    decrypt_vector_db_api_key,
    decrypt_vector_db_connection_string,
    ensure_vendor_pgvector_default,
    get_active_vector_db,
    is_vector_db_catalog_enabled,
)
from local_rag.db.vector_db_catalog_types import VectorDbCatalogRow, VectorDbStatus


def resolve_active_vector_db_config(org_id: str | None = None) -> VectorDbCatalogRow | None:
    """Org-scoped active catalog row, falling back to vendor default."""
    if not is_vector_db_catalog_enabled():
        return None
    from local_rag.org.context import get_active_org_id

    oid = (org_id or get_active_org_id() or "").strip() or None
    ensure_vendor_pgvector_default()
    row = get_active_vector_db(oid)
    if row is not None and row.status == VectorDbStatus.ACTIVE:
        return row
    return None


def resolve_catalog_db_type(org_id: str | None = None) -> str | None:
    row = resolve_active_vector_db_config(org_id)
    if row is None:
        return None
    return row.db_type.value


def resolve_pgvector_dsn_from_catalog(org_id: str | None = None) -> str | None:
    row = resolve_active_vector_db_config(org_id)
    if row is None or not row.connection_string_enc:
        return None
    dsn = decrypt_vector_db_connection_string(row)
    return dsn.strip() or None


def resolve_pgvector_table_from_catalog(org_id: str | None = None) -> str | None:
    row = resolve_active_vector_db_config(org_id)
    if row is None:
        return None
    table = row.extra_config.get("table")
    if table:
        return str(table).strip()
    return None


def resolve_qdrant_url_from_catalog(org_id: str | None = None) -> str | None:
    row = resolve_active_vector_db_config(org_id)
    if row is None:
        return None
    endpoint = (row.endpoint or "").strip()
    return endpoint or None


def resolve_qdrant_api_key_from_catalog(org_id: str | None = None) -> str | None:
    row = resolve_active_vector_db_config(org_id)
    if row is None or not row.api_key_enc:
        return None
    key = decrypt_vector_db_api_key(row)
    return key.strip() or None


def resolve_qdrant_collection_from_catalog(org_id: str | None = None) -> str | None:
    row = resolve_active_vector_db_config(org_id)
    if row is None:
        return None
    name = (row.collection_name or "").strip()
    return name or None


def resolve_chroma_connection_from_catalog(org_id: str | None = None) -> dict[str, Any] | None:
    row = resolve_active_vector_db_config(org_id)
    if row is None or row.db_type.value != "chroma":
        return None
    host = (row.endpoint or "").strip()
    if not host:
        return None
    port = row.port if row.port is not None else 8000
    ssl_raw = str(row.extra_config.get("ssl", "")).strip().lower()
    ssl = ssl_raw in {"1", "true", "yes"}
    return {"host": host, "port": port, "ssl": ssl}


def catalog_pool_key(org_id: str | None = None) -> str:
    row = resolve_active_vector_db_config(org_id)
    if row is not None:
        return f"catalog:{row.id}"
    dsn = os.getenv("PGVECTOR_DSN", "").strip() or os.getenv("DATABASE_URL", "").strip()
    return f"env:{hash(dsn) if dsn else 'none'}"
