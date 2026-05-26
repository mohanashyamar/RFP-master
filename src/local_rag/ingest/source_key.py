"""Stable ``metadata.source`` keys for multi-file ingest (avoid basename collisions)."""

from __future__ import annotations

from pathlib import Path

from local_rag.runtime_config.access import active_rag_config


def ingest_source_key(filepath: Path, *, staging_roots: list[Path] | None = None) -> str:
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
    return resolved.name


def source_lookup_keys(source_key: str) -> list[str]:
    """Keys used when reading existing chunks (canonical key + optional legacy basename)."""
    keys = [source_key]
    if active_rag_config().ingest.legacy_basename_source_keys:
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
