"""Resolve ingest limits with per-org overrides."""

from __future__ import annotations

import os

from local_rag.db.org_ingest_config_store import get_org_ingest_config
from local_rag.ingest.limits_env import (
    DEFAULT_INGEST_ORG_CHUNK_QUOTA,
    DEFAULT_PARSE_MAX_FILE_BYTES,
    DEFAULT_PARSE_MAX_SECTION_BYTES,
    MIN_PARSE_BUDGET_BYTES,
)

_DEFAULT_MAX_FILES = 5000
_DEFAULT_MAX_STAGED_BYTES = 5 * 1024 * 1024 * 1024
_DEFAULT_ORG_CONCURRENCY = 2


def _resolve_org_id(org_id: str | None) -> str:
    oid = (org_id or "").strip()
    if oid:
        return oid
    try:
        from local_rag.org.context import get_active_org_id

        return (get_active_org_id() or "").strip()
    except Exception:
        return ""


def _positive_int_env(key: str, default: int, *, minimum: int = 1) -> int:
    raw = os.getenv(key, str(default)).strip()
    try:
        return max(minimum, int(raw))
    except ValueError:
        return max(minimum, default)


def resolve_ingest_org_chunk_quota(org_id: str | None = None) -> int:
    oid = _resolve_org_id(org_id)
    if oid:
        row = get_org_ingest_config(oid)
        if row is not None and row.chunk_quota is not None:
            return max(0, int(row.chunk_quota))
    return _positive_int_env(
        "INGEST_ORG_CHUNK_QUOTA",
        DEFAULT_INGEST_ORG_CHUNK_QUOTA,
        minimum=0,
    )


def resolve_max_parsed_section_bytes(org_id: str | None = None) -> int:
    oid = _resolve_org_id(org_id)
    if oid:
        row = get_org_ingest_config(oid)
        if row is not None and row.max_section_bytes is not None:
            return max(MIN_PARSE_BUDGET_BYTES, int(row.max_section_bytes))
    return _positive_int_env(
        "INGEST_PARSE_MAX_SECTION_BYTES",
        DEFAULT_PARSE_MAX_SECTION_BYTES,
        minimum=MIN_PARSE_BUDGET_BYTES,
    )


def resolve_max_parsed_file_bytes(org_id: str | None = None) -> int:
    oid = _resolve_org_id(org_id)
    if oid:
        row = get_org_ingest_config(oid)
        if row is not None and row.max_file_bytes is not None:
            return max(MIN_PARSE_BUDGET_BYTES, int(row.max_file_bytes))
    return _positive_int_env(
        "INGEST_PARSE_MAX_FILE_BYTES",
        DEFAULT_PARSE_MAX_FILE_BYTES,
        minimum=MIN_PARSE_BUDGET_BYTES,
    )


def resolve_ingest_max_concurrent_per_org(org_id: str | None = None) -> int:
    oid = _resolve_org_id(org_id)
    if oid:
        row = get_org_ingest_config(oid)
        if row is not None and row.max_concurrent_jobs is not None:
            return max(1, int(row.max_concurrent_jobs))
    return _positive_int_env("INGEST_MAX_CONCURRENT_PER_ORG", _DEFAULT_ORG_CONCURRENCY)


def resolve_ingest_max_files_per_start(org_id: str | None = None) -> int:
    oid = _resolve_org_id(org_id)
    if oid:
        row = get_org_ingest_config(oid)
        if row is not None and row.max_files_per_start is not None:
            return max(1, int(row.max_files_per_start))
    return _positive_int_env("INGEST_MAX_FILES_PER_START", _DEFAULT_MAX_FILES)


def resolve_ingest_max_staged_bytes(org_id: str | None = None) -> int:
    oid = _resolve_org_id(org_id)
    if oid:
        row = get_org_ingest_config(oid)
        if row is not None and row.max_staged_bytes is not None:
            return max(1, int(row.max_staged_bytes))
    return _positive_int_env("INGEST_MAX_STAGED_BYTES", _DEFAULT_MAX_STAGED_BYTES)


def resolve_allowed_extensions(org_id: str | None = None) -> set[str] | None:
    """Return dotted lowercase extensions, or None to use platform defaults."""
    oid = _resolve_org_id(org_id)
    if not oid:
        return None
    row = get_org_ingest_config(oid)
    if row is None or row.allowed_extensions is None:
        return None
    return {f".{ext.lstrip('.')}" for ext in row.allowed_extensions}


def effective_org_ingest_config_payload(org_id: str) -> dict[str, object]:
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    row = get_org_ingest_config(org_id)
    platform_extensions = sorted(ext.lstrip(".") for ext in SUPPORTED_EXTENSIONS)
    resolved_extensions = resolve_allowed_extensions(org_id)
    ext_list = (
        sorted(ext.lstrip(".") for ext in resolved_extensions)
        if resolved_extensions is not None
        else platform_extensions
    )
    return {
        "org_id": (org_id or "").strip(),
        "configured": row is not None,
        "chunk_quota": resolve_ingest_org_chunk_quota(org_id),
        "max_file_bytes": resolve_max_parsed_file_bytes(org_id),
        "max_section_bytes": resolve_max_parsed_section_bytes(org_id),
        "max_concurrent_jobs": resolve_ingest_max_concurrent_per_org(org_id),
        "max_files_per_start": resolve_ingest_max_files_per_start(org_id),
        "max_staged_bytes": resolve_ingest_max_staged_bytes(org_id),
        "allowed_extensions": ext_list,
        "platform_defaults": {
            "chunk_quota": _positive_int_env(
                "INGEST_ORG_CHUNK_QUOTA",
                DEFAULT_INGEST_ORG_CHUNK_QUOTA,
                minimum=0,
            ),
            "max_file_bytes": DEFAULT_PARSE_MAX_FILE_BYTES,
            "max_section_bytes": DEFAULT_PARSE_MAX_SECTION_BYTES,
            "max_concurrent_jobs": _positive_int_env("INGEST_MAX_CONCURRENT_PER_ORG", _DEFAULT_ORG_CONCURRENCY),
            "max_files_per_start": _positive_int_env("INGEST_MAX_FILES_PER_START", _DEFAULT_MAX_FILES),
            "max_staged_bytes": _positive_int_env("INGEST_MAX_STAGED_BYTES", _DEFAULT_MAX_STAGED_BYTES),
            "allowed_extensions": platform_extensions,
        },
        "overrides": {
            "chunk_quota": row.chunk_quota if row else None,
            "max_file_bytes": row.max_file_bytes if row else None,
            "max_section_bytes": row.max_section_bytes if row else None,
            "max_concurrent_jobs": row.max_concurrent_jobs if row else None,
            "max_files_per_start": row.max_files_per_start if row else None,
            "max_staged_bytes": row.max_staged_bytes if row else None,
            "allowed_extensions": list(row.allowed_extensions) if row and row.allowed_extensions else None,
        },
    }
