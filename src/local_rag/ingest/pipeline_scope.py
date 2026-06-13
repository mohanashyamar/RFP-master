"""Ingest lifecycle helpers (running registry + active project resolution)."""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from local_rag.core.context import RAGContext


def resolve_ingest_project_id(ctx: RAGContext | None) -> str | None:
    from local_rag.project.context import get_active_project_id

    project_id = get_active_project_id()
    if project_id:
        return project_id
    if ctx is None:
        return None
    manifest = getattr(ctx, "manifest", None)
    if manifest is None:
        return None
    pid = getattr(manifest, "project_id", None)
    if pid:
        return str(pid)
    if hasattr(manifest, "to_dict"):
        raw = manifest.to_dict().get("project_id")
        return str(raw) if raw else None
    return None


@contextmanager
def ingest_running_scope(
    project_id: str | None,
    *,
    require_project_id: bool = True,
) -> Iterator[None]:
    from local_rag.org.context import get_active_org_id
    from local_rag.org.isolation import OrgIsolationError
    from local_rag.runtime_config.access import active_rag_config
    from local_rag.ingest.ingest_lock import ingest_file_lock
    from local_rag.ingest.ingest_distributed_lock import ingest_redis_lock
    from local_rag.ingest.running_registry import mark_ingest_finished, mark_ingest_started

    if require_project_id and not project_id:
        raise OrgIsolationError("project_id is required for ingest running scope")
    cfg = active_rag_config()
    db_path = cfg.active_vector_db_path()
    label = project_id or "global"
    org_id = get_active_org_id()
    with ingest_redis_lock(org_id=org_id, project_id=project_id, label=label):
        with ingest_file_lock(db_path, label=label, project_id=project_id):
            mark_ingest_started(project_id or label, org_id=org_id)
            try:
                yield
            finally:
                mark_ingest_finished(project_id or label, org_id=org_id)
