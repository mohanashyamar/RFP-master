"""Resolve dense vector store implementation from manifest index config."""

from __future__ import annotations

from typing import Any

from local_rag.index.dense.chroma_store import ChromaDenseStore
from local_rag.index.registry import resolve_backend_name


def dense_store_from_chroma_collection(
    collection: Any,
    *,
    embed_query,
    embed_documents=None,
) -> ChromaDenseStore:
    return ChromaDenseStore(
        collection,
        embed_query=embed_query,
        embed_documents=embed_documents,
    )


def resolve_runtime_dense_store() -> ChromaDenseStore | Any:
    """Return dense store for active runtime snapshot (Chroma default)."""
    from local_rag.db.vector_db_catalog_resolve import resolve_active_vector_db_config

    catalog_row = resolve_active_vector_db_config()
    name = resolve_backend_name(_active_index_config())
    if name == "pgvector":
        from local_rag.index.dense.pgvector_store import PgVectorDenseStore

        return PgVectorDenseStore.from_runtime_config(catalog_row=catalog_row)
    if name == "qdrant":
        from local_rag.index.dense.qdrant_store import QdrantDenseStore

        return QdrantDenseStore.from_runtime_config(catalog_row=catalog_row)
    from local_rag.vectorstore.cache import get_db

    manager = get_db()
    if manager._collection is None:
        raise RuntimeError("Vector store not ready.")
    return ChromaDenseStore(
        manager._collection,
        embed_query=manager._embed_fn_query,
        embed_documents=manager._embed_fn_doc,
    )


def _active_index_config() -> dict[str, Any] | None:
    try:
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
        if manifest is not None and hasattr(manifest, "index"):
            index = getattr(manifest, "index", None)
            if isinstance(index, dict):
                return index
    except Exception:
        pass
    return None
