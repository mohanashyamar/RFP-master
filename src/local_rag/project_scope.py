"""Per-project runtime scope (manifest + snapshot + project_id contextvars)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from local_rag.runtime_config.snapshot import RuntimeSnapshot, runtime_snapshot_context
from local_rag.runtime_config.state import request_manifest_context


def _extract_project_id(manifest: Any) -> str | None:
    if manifest is None:
        return None
    pid = getattr(manifest, "project_id", None)
    if pid:
        return str(pid)
    if isinstance(manifest, dict) and manifest.get("project_id"):
        return str(manifest["project_id"])
    return None


@contextmanager
def project_runtime_scope(
    manifest: Any,
    snapshot: RuntimeSnapshot | None = None,
) -> Iterator[RuntimeSnapshot]:
    """Run code under a project's manifest, runtime snapshot, and scoped project_id."""
    from local_rag.project.context import scoped_project_id

    snap = snapshot if snapshot is not None else RuntimeSnapshot.from_manifest(manifest)
    pid = _extract_project_id(manifest)
    if pid:
        with scoped_project_id(pid), request_manifest_context(manifest), runtime_snapshot_context(snap):
            yield snap
    else:
        with request_manifest_context(manifest), runtime_snapshot_context(snap):
            yield snap
