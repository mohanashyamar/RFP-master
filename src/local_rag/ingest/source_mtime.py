"""Source file mtime helpers for ingest metadata."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path


def source_last_modified_iso(filepath: Path) -> str:
    """Return UTC ISO8601 timestamp from filesystem mtime."""
    mtime = filepath.stat().st_mtime
    return datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
