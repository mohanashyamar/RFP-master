"""Path confinement helpers for filesystem writes under a trusted root."""

from __future__ import annotations

from pathlib import Path


def resolve_path_under_root(path: Path, root: Path) -> Path:
    """
    Resolve ``path`` and ensure it stays under ``root``.

    Raises ``ValueError`` when the resolved path escapes ``root``.
    """
    resolved = path.resolve()
    root_resolved = root.resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"Path escapes allowed root: {path}") from exc
    return resolved


def write_text_under_root(path: Path, root: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Write UTF-8 text only when ``path`` resolves inside ``root``."""
    safe = resolve_path_under_root(path, root)
    safe.parent.mkdir(parents=True, exist_ok=True)
    safe.write_text(text, encoding=encoding)


def replace_file_under_root(source: Path, target: Path, root: Path) -> None:
    """Atomically replace ``target`` with ``source`` when both are under ``root``."""
    safe_source = resolve_path_under_root(source, root)
    safe_target = resolve_path_under_root(target, root)
    import os

    os.replace(safe_source, safe_target)
