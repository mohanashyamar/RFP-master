"""Kernel facade for index mutations (no Chroma handles in api/routes)."""

from __future__ import annotations

from local_rag.vectorstore import bump_kb_revision_marker, get_db


def get_chunk_count() -> int:
    """Return indexed chunk count for the active store binding."""
    return get_db().count()


def delete_chunks_by_source(source: str) -> int:
    """Remove all chunks for a source file and rebuild BM25."""
    mgr = get_db()
    if not mgr.is_ready():
        raise RuntimeError("Vector store not ready.")
    deleted = mgr.delete_by_source(source)
    mgr.rebuild_bm25_sidecar()
    bump_kb_revision_marker()
    return deleted


def rebuild_sparse_index() -> None:
    """Rebuild BM25 sidecar from the active Chroma collection."""
    get_db().rebuild_bm25_sidecar()


def reset_store_binding() -> None:
    """Drop in-memory collection handles (e.g. after clean)."""
    get_db().reset_binding()


def reload_store(*, force: bool = False) -> bool:
    """Reload embedding model and Chroma binding."""
    return get_db().load(force=force)


def reset_store_binding_for_path(db_path: str, collection_name: str) -> None:
    """Reset in-process binding when path and collection match the active store."""
    from local_rag import config
    active = str(config.active_vector_db_path().resolve())
    if active != str(db_path):
        return
    if config.active_collection_name() != collection_name:
        return
    get_db().reset_binding()


def list_metadata_values(field: str, *, limit: int = 200) -> list[str]:
    """Distinct metadata values for the active project's Chroma collection."""
    from local_rag import config
    from local_rag.index.metadata_values import list_metadata_field_values

    import chromadb

    if not get_db().is_ready():
        return []
    client = chromadb.PersistentClient(path=str(config.active_vector_db_path()))
    try:
        collection = client.get_collection(name=config.active_collection_name())
    except Exception:
        return []
    return list_metadata_field_values(collection, field, limit=limit)
