"""Rich ingest progress events for API job snapshots."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

ProgressCallback = Callable[..., None]


def emit_ingest_progress(
    on_progress: ProgressCallback | None,
    phase: str,
    completed: int,
    total: int,
    **fields: Any,
) -> None:
    if on_progress is None:
        return
    try:
        on_progress(phase, completed, total, **fields)
    except TypeError:
        on_progress(phase, completed, total)
