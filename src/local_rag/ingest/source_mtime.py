"""Source file mtime helpers for ingest metadata."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from local_rag.logger import log


def source_last_modified_iso(filepath: Path) -> str | None:
    """Return UTC ISO8601 timestamp from filesystem mtime, or None if unavailable."""
    try:
        mtime = filepath.stat().st_mtime
    except OSError as exc:
        log.warning(
            "source_last_modified unavailable for %s: %s",
            filepath,
            exc,
        )
        return None
    return datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
