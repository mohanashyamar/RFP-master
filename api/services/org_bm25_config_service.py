"""Business logic for org BM25 storage config."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_bm25_config_store import (
    delete_org_bm25_config,
    effective_org_bm25_payload,
    upsert_org_bm25_config,
)
from local_rag.db.organization_store import ensure_organization


def get_org_bm25(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    return effective_org_bm25_payload(org_id)


def patch_org_bm25(
    org_id: str,
    *,
    storage_backend: str | None = None,
    bucket_name: str | None = None,
    prefix: str | None = None,
    endpoint_url: str | None = None,
    credentials: dict[str, str] | None = None,
    clear_credentials: bool = False,
) -> dict[str, Any]:
    ensure_organization(org_id)
    upsert_org_bm25_config(
        org_id,
        storage_backend=storage_backend,
        bucket_name=bucket_name,
        prefix=prefix,
        endpoint_url=endpoint_url,
        credentials_plain=credentials,
        clear_credentials=clear_credentials,
    )
    return get_org_bm25(org_id)


def delete_org_bm25(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    delete_org_bm25_config(org_id)
    return get_org_bm25(org_id)
