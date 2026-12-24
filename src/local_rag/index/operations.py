"""Kernel facade for index mutations (no Chroma handles in api/routes)."""

from __future__ import annotations

from local_rag.vectorstore import bump_kb_revision_marker, get_db


def get_chunk_count() -> int:
    """Return indexed chunk count for the active store binding."""
    from local_rag.vectorstore.search import status

    return int(status().chunk_count or 0)


def delete_chunks_by_source(source: str, *, org_id: str | None = None, project_id: str | None = None) -> int:
    """Remove all chunks for a source file, rebuild BM25, and record erasure audit."""
    from local_rag.index.cache_invalidation import invalidate_kb_caches
    from local_rag.index.dense.factory import resolve_runtime_dense_store
    from local_rag.index.registry import resolve_backend_name
    from local_rag.runtime_config.state import get_request_manifest
    from local_rag.security.erasure_audit import log_erasure_event
    from local_rag.security.request_principal import get_request_principal

    manifest = get_request_manifest()
    index = getattr(manifest, "index", None) if manifest is not None else None
    backend = resolve_backend_name(index if isinstance(index, dict) else None)
    if backend == "chroma":
        mgr = get_db()
        if not mgr.is_ready():
            raise RuntimeError("Vector store not ready.")
        deleted = mgr.delete_by_source(source)
        mgr.rebuild_bm25_sidecar()
    else:
        store = resolve_runtime_dense_store()
        if not store.is_ready():
            raise RuntimeError("Vector store not ready.")
        resolved_org = org_id
        if not resolved_org:
            from local_rag.org.context import get_active_org_id

            resolved_org = get_active_org_id()
        deleted = store.delete_by_source(source, org_id=resolved_org)
        from local_rag import config
        from local_rag.index.bm25_store import rebuild_bm25_from_dense_store

        rebuild_bm25_from_dense_store(
            store,
            db_path=config.active_bm25_path(),
            org_id=resolved_org,
        )
    bump_kb_revision_marker()
    from local_rag.index.bm25_sidecar import get_bm25_sidecar

    get_bm25_sidecar().reload_payload()
    invalidate_kb_caches(project_id=project_id)
    actor = get_request_principal()
    log_erasure_event(
        org_id=org_id,
        project_id=project_id,
        source=source,
        deleted_chunks=deleted,
        actor=actor.user_id if actor is not None else None,
    )
    return deleted


def rebuild_sparse_index() -> None:
    """Rebuild BM25 sidecar from the active dense store."""
    from local_rag import config
    from local_rag.index.bm25_sidecar import get_bm25_sidecar
    from local_rag.index.registry import resolve_backend_name
    from local_rag.runtime_config.state import get_request_manifest

    manifest = get_request_manifest()
    index = getattr(manifest, "index", None) if manifest is not None else None
    backend = resolve_backend_name(index if isinstance(index, dict) else None)
    if backend == "chroma":
        get_db().rebuild_bm25_sidecar()
    else:
        from local_rag.index.bm25_store import rebuild_bm25_from_dense_store
        from local_rag.index.dense.factory import resolve_runtime_dense_store
        from local_rag.org.context import get_active_org_id

        store = resolve_runtime_dense_store()
        rebuild_bm25_from_dense_store(
            store,
            db_path=config.active_bm25_path(),
            org_id=get_active_org_id(),
        )
        get_bm25_sidecar().reload_payload()
    bump_kb_revision_marker()


def reset_store_binding() -> None:
    """Drop in-memory collection handles (e.g. after clean)."""
    get_db().reset_binding()


def reload_store(*, force: bool = False) -> bool:
    """Reload the active dense backend and BM25 sidecar."""
    from local_rag.index.runtime_status import active_backend_name
    from local_rag.vectorstore.search import load

    if active_backend_name() == "chroma":
        return get_db().load(force=force)
    return load()


def reset_store_binding_for_path(db_path: str, collection_name: str) -> None:
    """Reset in-process binding when path and collection match the active store."""
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    active = str(cfg.active_vector_db_path().resolve())
    if active != str(db_path):
        return
    if cfg.active_collection_name() != collection_name:
        return
    get_db().reset_binding()


def list_metadata_values(field: str, *, limit: int = 200) -> list[str]:
    """Distinct metadata values for the active project's Chroma collection."""
    manager = get_db()
    if not manager.is_ready():
        return []
    return manager.list_metadata_values(field, limit=limit)
