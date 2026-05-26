"""Kernel ingest file limits (aligned with API upload cap by default)."""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_MAX_INGEST_FILE_BYTES = 100 * 1024 * 1024


def max_ingest_file_bytes() -> int:
    raw = os.environ.get("MAX_UPLOAD_BYTES", "").strip()
    if raw.isdigit():
        return int(raw)
    return DEFAULT_MAX_INGEST_FILE_BYTES


def check_file_size_limit(filepath: Path) -> str | None:
    """Return an error message when the file exceeds the ingest size limit."""
    try:
        size = filepath.stat().st_size
    except OSError as exc:
        return f"{filepath.name}: cannot read file size ({exc})"
    limit = max_ingest_file_bytes()
    if size > limit:
        return (
            f"{filepath.name}: file too large ({size} bytes > {limit} byte limit)"
        )
    return None
