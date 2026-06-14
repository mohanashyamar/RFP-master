"""Business logic for org ingest configuration."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_ingest_config_resolve import effective_org_ingest_config_payload
from local_rag.db.org_ingest_config_store import delete_org_ingest_config, upsert_org_ingest_config
from local_rag.db.organization_store import ensure_organization


def get_org_ingest_config(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    return effective_org_ingest_config_payload(org_id)


def patch_org_ingest_config(
    org_id: str,
    *,
    chunk_quota: int | None = None,
    max_file_bytes: int | None = None,
    max_section_bytes: int | None = None,
    max_concurrent_jobs: int | None = None,
    max_files_per_start: int | None = None,
    max_staged_bytes: int | None = None,
    allowed_extensions: list[str] | None = None,
    clear_allowed_extensions: bool = False,
    reset_to_platform_defaults: bool = False,
) -> dict[str, Any]:
    ensure_organization(org_id)
    if reset_to_platform_defaults:
        delete_org_ingest_config(org_id)
        return get_org_ingest_config(org_id)
    if max_file_bytes is not None and max_section_bytes is not None:
        if max_file_bytes < max_section_bytes:
            raise ValueError("max_file_bytes must be >= max_section_bytes")
    upsert_org_ingest_config(
        org_id,
        chunk_quota=chunk_quota,
        max_file_bytes=max_file_bytes,
        max_section_bytes=max_section_bytes,
        max_concurrent_jobs=max_concurrent_jobs,
        max_files_per_start=max_files_per_start,
        max_staged_bytes=max_staged_bytes,
        allowed_extensions=allowed_extensions,
        clear_allowed_extensions=clear_allowed_extensions,
    )
    return get_org_ingest_config(org_id)
