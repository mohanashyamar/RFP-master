"""Manifest schema migrations (v1 only in MVP)."""

from __future__ import annotations

from typing import Any

from local_rag.project.errors import ManifestVersionTooNew

CURRENT_SCHEMA_VERSION = 1


def migrate_manifest(data: dict[str, Any]) -> dict[str, Any]:
    version = int(data.get("schema_version", 1))
    if version > CURRENT_SCHEMA_VERSION:
        raise ManifestVersionTooNew(
            f"Manifest schema_version {version} is newer than supported {CURRENT_SCHEMA_VERSION}."
        )
    if version < 1:
        data["schema_version"] = 1
    return data
