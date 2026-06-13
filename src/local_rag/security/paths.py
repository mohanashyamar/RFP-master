"""Path confinement helpers for filesystem writes under a trusted root."""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath

from local_rag.logger import log

_FILENAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,254}$")

# Explicit allowlist for kernel writes under a confined root (extend when adding new artifacts).
_KNOWN_WRITABLE_NAMES = frozenset(
    {
        "credentials.json",
        "registry.json",
        "registry.json.tmp",
        "bm25_corpus.json",
        "bm25_corpus.json.tmp",
        "bm25_index.hmac",
        "bm25_index.hmac.tmp",
    }
)


def _validated_filename_segment(name: str) -> str:
    """Return a single path segment safe for use under a confined root."""
    normalized = name.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    if len(parts) != 1:
        log.warning("[security] Path confinement violation path=%s", name)
        raise ValueError(f"Invalid relative path: {name}")
    segment = parts[0]
    if segment in (".", "..") or not _FILENAME_PATTERN.fullmatch(segment):
        log.warning("[security] Path confinement violation path=%s", name)
        raise ValueError(f"Invalid relative path: {name}")
    if segment not in _KNOWN_WRITABLE_NAMES:
        log.warning("[security] Path confinement violation path=%s", name)
        raise ValueError(f"Relative path not allowlisted: {name}")
    return segment


def _resolve_child_path(root: Path, relative_path: str) -> Path:
    """Resolve a validated single-segment path under ``root``."""
    segment = _validated_filename_segment(relative_path)
    root_resolved = root.resolve()
    safe = (root_resolved / segment).resolve()
    try:
        safe.relative_to(root_resolved)
    except ValueError as exc:
        log.warning("[security] Path confinement violation path=%s", relative_path)
        raise ValueError(f"Path escapes allowed root: {relative_path}") from exc
    return safe


def resolve_path_under_root(path: Path, root: Path) -> Path:
    """
    Resolve ``path`` and ensure it stays under ``root``.

    Raises ``ValueError`` when the resolved path escapes ``root``.
    """
    root_resolved = root.resolve()
    resolved = path.resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        log.warning("[security] Path confinement violation path=%s", path)
        raise ValueError(f"Path escapes allowed root: {path}") from exc
    return resolved


def _write_utf8_file(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Write UTF-8 text at an already-confined absolute path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode="w", encoding=encoding, newline="\n") as handle:
        handle.write(text)


def write_text_under_root(
    root: Path,
    relative_path: str,
    text: str,
    *,
    encoding: str = "utf-8",
) -> None:
    """Write UTF-8 text under ``root`` using a safe relative path segment."""
    safe = _resolve_child_path(root, relative_path)
    _write_utf8_file(safe, text, encoding=encoding)


def replace_file_under_root(root: Path, source_name: str, target_name: str) -> None:
    """Atomically replace ``target_name`` with ``source_name`` under ``root``."""
    safe_source = _resolve_child_path(root, source_name)
    safe_target = _resolve_child_path(root, target_name)
    os.replace(safe_source, safe_target)
