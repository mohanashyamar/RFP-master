"""Resolve per-org BM25 storage settings."""

from __future__ import annotations

import os

from local_rag.db.org_bm25_config_store import decrypt_org_bm25_credentials, get_org_bm25_config
from local_rag.db.org_bm25_config_types import BM25_BACKEND_LOCAL, ResolvedBm25StorageConfig
from local_rag.index.bm25_object_storage import BM25_STORAGE_DEFAULT_PREFIX


def _non_empty(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    return cleaned or None


def _row_or_env(row_value: str | None, env_value: str) -> str | None:
    return _non_empty(row_value) or _non_empty(env_value)


def _normalize_prefix(prefix: str) -> str:
    cleaned = prefix.strip() or BM25_STORAGE_DEFAULT_PREFIX
    return cleaned if cleaned.endswith("/") else f"{cleaned}/"


def _resolve_storage_backend(row) -> str:
    row_backend = _non_empty(row.storage_backend if row else None)
    env_backend = _non_empty(os.getenv("BM25_STORAGE_BACKEND", BM25_BACKEND_LOCAL))
    return (row_backend or env_backend or BM25_BACKEND_LOCAL).lower()


def _resolve_endpoint_url(row) -> str | None:
    row_endpoint = _non_empty(row.endpoint_url if row else None)
    env_endpoint = _non_empty(os.getenv("AWS_ENDPOINT_URL", "")) or _non_empty(os.getenv("S3_ENDPOINT_URL", ""))
    return row_endpoint or env_endpoint


def resolve_bm25_storage_config(org_id: str | None = None) -> ResolvedBm25StorageConfig:
    oid = (org_id or "").strip() or None
    row = get_org_bm25_config(oid) if oid else None
    creds = decrypt_org_bm25_credentials(row) if row else {}
    prefix_raw = _row_or_env(row.prefix if row else None, os.getenv("BM25_PREFIX", BM25_STORAGE_DEFAULT_PREFIX))
    return ResolvedBm25StorageConfig(
        org_id=oid,
        storage_backend=_resolve_storage_backend(row),
        bucket_name=_row_or_env(row.bucket_name if row else None, os.getenv("BM25_BUCKET_NAME", "")),
        prefix=_normalize_prefix(prefix_raw or BM25_STORAGE_DEFAULT_PREFIX),
        endpoint_url=_resolve_endpoint_url(row),
        access_key_id=creds.get("access_key_id") or None,
        secret_access_key=creds.get("secret_access_key") or None,
        session_token=creds.get("session_token") or None,
    )
