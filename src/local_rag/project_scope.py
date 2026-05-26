"""Per-project runtime scope (manifest + snapshot contextvars)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from local_rag.runtime_config.snapshot import RuntimeSnapshot, runtime_snapshot_context
from local_rag.runtime_config.state import request_manifest_context


@contextmanager
def project_runtime_scope(
    manifest: Any,
    snapshot: RuntimeSnapshot | None = None,
) -> Iterator[RuntimeSnapshot]:
    """Run code under a project's manifest and runtime snapshot."""
    snap = snapshot if snapshot is not None else RuntimeSnapshot.from_manifest(manifest)
    with request_manifest_context(manifest), runtime_snapshot_context(snap):
        yield snap
