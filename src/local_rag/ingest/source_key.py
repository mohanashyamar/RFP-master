"""Stable ``metadata.source`` keys for multi-file ingest (avoid basename collisions)."""

from __future__ import annotations

from pathlib import Path

from local_rag.logger import log
from local_rag.runtime_config.access import active_rag_config

_legacy_basename_keys: bool | None = None


def reset_source_lookup_config_cache() -> None:
    """Clear cached ingest source-key settings (call after config refresh)."""
    global _legacy_basename_keys
    _legacy_basename_keys = None


def _legacy_basename_source_keys_enabled() -> bool:
    global _legacy_basename_keys
    if _legacy_basename_keys is None:
        _legacy_basename_keys = active_rag_config().ingest.legacy_basename_source_keys
    return _legacy_basename_keys


def ingest_source_key(
    filepath: Path,
    *,
    staging_roots: list[Path] | None = None,
    project_id: str | None = None,
) -> str:
    """
    Return a stable source identifier for chunk metadata.

    Prefer a path relative to a staging root; fall back to basename for legacy paths.
    """
    resolved = filepath.resolve()
    if staging_roots:
        for root in staging_roots:
            root_resolved = root.resolve()
            try:
                return resolved.relative_to(root_resolved).as_posix()
            except ValueError:
                continue
    if project_id and not _legacy_basename_source_keys_enabled():
        raise ValueError(
            f"Cannot derive scoped source key for {resolved}: no staging_roots match. "
            f"Ensure files are staged under project {project_id!r} uploads directory."
        )
    log.warning(
        "ingest_source_key: no staging_roots match for %s; using basename %r "
        "(collision risk for duplicate filenames)",
        resolved,
        resolved.name,
    )
    return resolved.name


def source_lookup_keys(source_key: str) -> list[str]:
    """Keys used when reading existing chunks (canonical key + optional legacy basename)."""
    keys = [source_key]
    if _legacy_basename_source_keys_enabled():
        base = Path(source_key).name
        if base and base not in keys:
            keys.append(base)
    return keys


def source_lookup_keys_legacy(source_key: str) -> list[str]:
    """Explicit legacy lookup (basename alias) for migration tooling."""
    keys = [source_key]
    base = Path(source_key).name
    if base and base not in keys:
        keys.append(base)
    return keys
