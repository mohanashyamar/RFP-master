"""Path confinement helpers for filesystem writes under a trusted root."""

from __future__ import annotations

import os
from pathlib import Path


def _resolve_child_path(root: Path, relative_path: str) -> Path:
    """Resolve ``relative_path`` under ``root``; reject traversal."""
    relative = Path(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Invalid relative path: {relative_path}")
    root_resolved = root.resolve()
    safe = (root_resolved / relative).resolve()
    try:
        safe.relative_to(root_resolved)
    except ValueError as exc:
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
        raise ValueError(f"Path escapes allowed root: {path}") from exc
    return resolved


def write_text_under_root(
    root: Path,
    relative_path: str,
    text: str,
    *,
    encoding: str = "utf-8",
) -> None:
    """Write UTF-8 text under ``root`` using a safe relative path segment."""
    safe = _resolve_child_path(root, relative_path)
    safe.parent.mkdir(parents=True, exist_ok=True)
    safe.write_text(text, encoding=encoding)


def replace_file_under_root(root: Path, source_name: str, target_name: str) -> None:
    """Atomically replace ``target_name`` with ``source_name`` under ``root``."""
    safe_source = _resolve_child_path(root, source_name)
    safe_target = _resolve_child_path(root, target_name)
    os.replace(safe_source, safe_target)
