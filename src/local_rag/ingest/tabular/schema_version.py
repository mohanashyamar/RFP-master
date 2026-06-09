"""Tabular index metadata schema version tracking."""

from __future__ import annotations

import logging

TABULAR_INDEX_SCHEMA_VERSION = 3
_TABULAR_STAMP_KEY = "tabular_index_schema_version"

_log = logging.getLogger(__name__)


def stamp_tabular_schema_version(manifest_dict: dict) -> dict:
    """Record the tabular metadata schema version on the manifest index fingerprint."""
    fingerprint = dict(manifest_dict.get("index_fingerprint") or {})
    fingerprint[_TABULAR_STAMP_KEY] = TABULAR_INDEX_SCHEMA_VERSION
    manifest_dict["index_fingerprint"] = fingerprint
    return manifest_dict


def tabular_schema_version_from_manifest(manifest_dict: dict | None) -> int | None:
    if not manifest_dict:
        return None
    fingerprint = manifest_dict.get("index_fingerprint") or {}
    raw = fingerprint.get(_TABULAR_STAMP_KEY)
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def is_tabular_index_stale(manifest_dict: dict | None) -> bool:
    """True when indexed chunks may lack tabular metadata fields."""
    version = tabular_schema_version_from_manifest(manifest_dict)
    if version is None:
        return True
    return version < TABULAR_INDEX_SCHEMA_VERSION


def warn_if_tabular_index_stale(project_id: str, manifest_dict: dict | None) -> None:
    if not is_tabular_index_stale(manifest_dict):
        return
    _log.warning(
        "Project %r tabular index schema is stale — re-ingest required for "
        "sheet_name, chunk_kind, period, absent_in, columns, and column_types metadata filters.",
        project_id,
    )
