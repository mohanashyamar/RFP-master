"""Manifest-driven security policy checks."""

from __future__ import annotations

from typing import Any

from local_rag.db_crypto import DbEncryptionError, is_db_encryption_enabled
from local_rag.logger import log


def manifest_requires_db_encryption(manifest: Any) -> bool:
    if manifest is None:
        return False
    if hasattr(manifest, "security"):
        security = manifest.security or {}
    elif isinstance(manifest, dict):
        security = manifest.get("security") or {}
    else:
        return False
    if not isinstance(security, dict):
        return False
    return bool(security.get("db_encryption"))


def enforce_manifest_db_encryption(manifest: Any = None) -> None:
    """Raise when manifest requires encryption but no key is configured."""
    if manifest is None:
        try:
            from local_rag.runtime_config.state import get_active_manifest
            manifest = get_active_manifest()
        except Exception:
            manifest = None
    if not manifest_requires_db_encryption(manifest):
        return
    if not is_db_encryption_enabled():
        manifest_name = getattr(manifest, "project_id", None) or "unknown"
        log.error(
            "[security] DB encryption required but key missing manifest=%s",
            manifest_name,
        )
        raise DbEncryptionError(
            "Project security.db_encryption is enabled but SMARTD_DB_ENCRYPTION_KEY is not set."
        )
