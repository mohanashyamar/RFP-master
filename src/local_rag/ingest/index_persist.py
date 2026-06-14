"""Open ingest target collection/store for the configured index backend."""

from __future__ import annotations

from typing import Any

from local_rag.index.registry import resolve_backend_name


class IngestConfigError(ValueError):
    """Raised when ingest cannot resolve index backend from runtime config."""


def resolve_ingest_backend_name(*, allow_unscoped: bool = False) -> str:
    from local_rag.runtime_config.state import get_request_manifest

    manifest = get_request_manifest()
    if manifest is None:
        if allow_unscoped:
            return "chroma"
        raise IngestConfigError("Request manifest required for ingest backend resolution")
    index = getattr(manifest, "index", None)
    if not isinstance(index, dict):
        if allow_unscoped:
            return "chroma"
        raise IngestConfigError("Manifest index config missing or invalid")
    return resolve_backend_name(index)


def _index_config_from_runtime(*, allow_unscoped: bool = False) -> dict | None:
    from local_rag.runtime_config.state import get_request_manifest

    manifest = get_request_manifest()
    if manifest is None:
        if allow_unscoped:
            return None
        raise IngestConfigError("Request manifest required for ingest index config")
    index = getattr(manifest, "index", None)
    if not isinstance(index, dict):
        if allow_unscoped:
            return None
        raise IngestConfigError("Manifest index config missing or invalid")
    return index


def resolve_ingest_dense_store(
    *,
    collection: Any,
    embedding_fn,
    backend: str | None = None,
) -> Any | None:
    """Return dense store for incremental writes when backend is not raw Chroma."""
    from local_rag.db.vector_db_catalog_resolve import resolve_active_vector_db_config

    catalog_row = resolve_active_vector_db_config()
    resolved_backend = backend or resolve_ingest_backend_name()
    if resolved_backend == "chroma":
        if embedding_fn is None or collection is None:
            return None
        from local_rag.index.dense.chroma_store import ChromaDenseStore

        return ChromaDenseStore(
            collection,
            embed_query=lambda texts: embedding_fn(texts),
            embed_documents=embedding_fn,
        )
    if resolved_backend == "pgvector":
        from local_rag.index.dense.pgvector_store import PgVectorDenseStore

        return PgVectorDenseStore.from_runtime_config(catalog_row=catalog_row)
    if resolved_backend == "qdrant":
        from local_rag.index.dense.qdrant_store import QdrantDenseStore

        return QdrantDenseStore.from_runtime_config(catalog_row=catalog_row)
    return None


def open_ingest_collection(
    *,
    clean_first: bool,
    embedding_fn,
    dry_run: bool = False,
    backend: str | None = None,
    allow_unscoped: bool = False,
):
    """Return ``(collection_or_none, clean_first_guard, dense_store)``."""
    resolved_backend = backend or resolve_ingest_backend_name(allow_unscoped=allow_unscoped)
    dense_store = resolve_ingest_dense_store(
        collection=None,
        embedding_fn=embedding_fn,
        backend=resolved_backend,
    )
    if clean_first and not dry_run and resolved_backend == "pgvector" and dense_store is not None:
        from local_rag.index.dense.pgvector_hnsw import drop_hnsw_indexes_for_slice
        from local_rag.org.context import get_active_org_id
        from local_rag.runtime_config.access import active_rag_config

        oid = (get_active_org_id() or "").strip()
        coll = active_rag_config().active_collection_name()
        if oid and coll:
            drop_hnsw_indexes_for_slice(
                table=dense_store._table,
                collection=coll,
                org_id=oid,
            )
    if resolved_backend != "chroma":
        return None, None, dense_store
    from local_rag.ingest.chroma_persist import open_chroma_collection

    collection, guard = open_chroma_collection(
        clean_first=clean_first,
        embedding_fn=embedding_fn,
        dry_run=dry_run,
    )
    return collection, guard, resolve_ingest_dense_store(
        collection=collection,
        embedding_fn=embedding_fn,
        backend=resolved_backend,
    )
