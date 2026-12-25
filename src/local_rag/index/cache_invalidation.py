"""Invalidate in-process caches after index mutations."""

from __future__ import annotations


def invalidate_kb_caches(*, project_id: str | None = None) -> None:
    """Drop vectorstore and generation pipeline caches for the active or given project."""
    from local_rag.generation.cache import invalidate_generation_pipeline_cache
    from local_rag.runtime_config.snapshot import RuntimeSnapshot, get_scoped_request_snapshot
    from local_rag.vectorstore.cache import evict_snapshot_key

    invalidate_generation_pipeline_cache(project_id=project_id)
    from local_rag.index.bm25_sidecar import reset_bm25_sidecar

    reset_bm25_sidecar()
    from local_rag.vectorstore.query_cache import get_hybrid_query_cache

    get_hybrid_query_cache().clear()
    snap = get_scoped_request_snapshot()
    if snap is not None:
        evict_snapshot_key(snap)
        return
    evict_snapshot_key(RuntimeSnapshot.current())
