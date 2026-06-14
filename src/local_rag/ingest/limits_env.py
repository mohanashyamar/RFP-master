"""Ingest limit env keys — shared defaults, parsing, and startup checks."""

from __future__ import annotations

import os

_MIB = 1024 * 1024

DEFAULT_INGEST_ORG_CHUNK_QUOTA = 0
DEFAULT_PARSE_MAX_SECTION_BYTES = 32 * _MIB
DEFAULT_PARSE_MAX_FILE_BYTES = 128 * _MIB
MIN_PARSE_BUDGET_BYTES = 1024

# Documented starting point for multi-tenant prod (not applied when env unset).
RECOMMENDED_PROD_ORG_CHUNK_QUOTA = 5_000_000


def _positive_int_env(key: str, default: int, *, minimum: int = 0) -> int:
    raw = os.getenv(key, str(default)).strip()
    try:
        return max(minimum, int(raw))
    except ValueError:
        return max(minimum, default)


def ingest_org_chunk_quota(org_id: str | None = None) -> int:
    if org_id is not None or _should_resolve_org_ingest_config():
        from local_rag.db.org_ingest_config_resolve import resolve_ingest_org_chunk_quota

        return resolve_ingest_org_chunk_quota(org_id)
    return _positive_int_env(
        "INGEST_ORG_CHUNK_QUOTA",
        DEFAULT_INGEST_ORG_CHUNK_QUOTA,
        minimum=0,
    )


def max_parsed_section_bytes(org_id: str | None = None) -> int:
    if org_id is not None or _should_resolve_org_ingest_config():
        from local_rag.db.org_ingest_config_resolve import resolve_max_parsed_section_bytes

        return resolve_max_parsed_section_bytes(org_id)
    return _positive_int_env(
        "INGEST_PARSE_MAX_SECTION_BYTES",
        DEFAULT_PARSE_MAX_SECTION_BYTES,
        minimum=MIN_PARSE_BUDGET_BYTES,
    )


def max_parsed_file_bytes(org_id: str | None = None) -> int:
    if org_id is not None or _should_resolve_org_ingest_config():
        from local_rag.db.org_ingest_config_resolve import resolve_max_parsed_file_bytes

        return resolve_max_parsed_file_bytes(org_id)
    return _positive_int_env(
        "INGEST_PARSE_MAX_FILE_BYTES",
        DEFAULT_PARSE_MAX_FILE_BYTES,
        minimum=MIN_PARSE_BUDGET_BYTES,
    )


def _should_resolve_org_ingest_config() -> bool:
    try:
        from local_rag.db.postgres import is_postgres_store_enabled

        return is_postgres_store_enabled()
    except Exception:
        return False


def validate_ingest_limit_configuration() -> list[str]:
    """Return fatal misconfiguration messages (empty when ok)."""
    issues: list[str] = []
    section_limit = max_parsed_section_bytes()
    file_limit = max_parsed_file_bytes()
    if file_limit < section_limit:
        issues.append(
            "INGEST_PARSE_MAX_FILE_BYTES "
            f"({file_limit}) must be >= INGEST_PARSE_MAX_SECTION_BYTES ({section_limit})."
        )
    return issues


def warn_ingest_limit_gaps() -> list[str]:
    """Return non-fatal operator warnings for production gaps."""
    from local_rag.ingest.limits import max_ingest_file_bytes

    warnings: list[str] = []
    if ingest_org_chunk_quota() <= 0 and _is_multi_tenant_deploy():
        warnings.append(
            "INGEST_ORG_CHUNK_QUOTA is 0 (unlimited per org). "
            f"Set a tier limit for production (e.g. {RECOMMENDED_PROD_ORG_CHUNK_QUOTA})."
        )
    file_limit = max_parsed_file_bytes()
    upload_limit = max_ingest_file_bytes()
    if file_limit < upload_limit:
        warnings.append(
            f"INGEST_PARSE_MAX_FILE_BYTES ({file_limit}) is below MAX_UPLOAD_BYTES "
            f"({upload_limit}); large uploads may fail at parse time."
        )
    elif file_limit < int(upload_limit * 1.25):
        recommended = int(upload_limit * 1.5)
        warnings.append(
            f"INGEST_PARSE_MAX_FILE_BYTES ({file_limit}) is tight vs MAX_UPLOAD_BYTES "
            f"({upload_limit}); consider >= {recommended} for PDF/Office expansion."
        )
    return warnings


def enforce_ingest_limit_configuration() -> None:
    """Raise when ingest limit env vars are internally inconsistent."""
    issues = validate_ingest_limit_configuration()
    if issues:
        raise RuntimeError("; ".join(issues))


def log_ingest_limit_warnings() -> None:
    from local_rag.logger import log

    for message in warn_ingest_limit_gaps():
        log.warning("[bootstrap] %s", message)


def _is_multi_tenant_deploy() -> bool:
    profile = os.getenv("CONFIG_PROFILE", "").strip().lower()
    if profile in {"prod", "production", "staging"}:
        return True
    return os.getenv("PROJECT_STORE", "").strip().lower() == "postgres"
