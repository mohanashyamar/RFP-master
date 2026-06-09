"""Open ingest target collection/store for the configured index backend."""

from __future__ import annotations

from typing import Any

from local_rag.index.registry import resolve_backend_name


def resolve_ingest_backend_name() -> str:
    try:
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
        if manifest is not None:
            index = getattr(manifest, "index", None)
            if isinstance(index, dict):
                return resolve_backend_name(index)
    except Exception:
        pass
    return "chroma"


def _index_config_from_runtime() -> dict | None:
    try:
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
        if manifest is not None:
            index = getattr(manifest, "index", None)
            if isinstance(index, dict):
                return index
    except Exception:
        pass
    return None


def resolve_ingest_dense_store(*, collection: Any, embedding_fn) -> Any | None:
    """Return dense store for incremental writes when backend is not raw Chroma."""
    backend = resolve_ingest_backend_name()
    if backend == "chroma":
        if embedding_fn is None or collection is None:
            return None
        from local_rag.index.dense.chroma_store import ChromaDenseStore

        return ChromaDenseStore(
            collection,
            embed_query=lambda texts: embedding_fn(texts),
            embed_documents=embedding_fn,
        )
    if backend == "pgvector":
        from local_rag.index.dense.pgvector_store import PgVectorDenseStore

        return PgVectorDenseStore.from_runtime_config()
    if backend == "qdrant":
        from local_rag.index.dense.qdrant_store import QdrantDenseStore

        return QdrantDenseStore.from_runtime_config()
    return None


def open_ingest_collection(*, clean_first: bool, embedding_fn, dry_run: bool = False):
    """Return ``(collection_or_none, clean_first_guard, dense_store)``."""
    backend = resolve_ingest_backend_name()
    dense_store = resolve_ingest_dense_store(collection=None, embedding_fn=embedding_fn)
    if backend != "chroma":
        return None, None, dense_store
    from local_rag.ingest.chroma_persist import open_chroma_collection

    collection, guard = open_chroma_collection(
        clean_first=clean_first,
        embedding_fn=embedding_fn,
        dry_run=dry_run,
    )
    return collection, guard, resolve_ingest_dense_store(collection=collection, embedding_fn=embedding_fn)
