"""Indexed source summaries from pgvector and Qdrant."""

from __future__ import annotations

from typing import Any

from local_rag.index.source_catalog import aggregate_indexed_sources


def dense_indexed_sources(
    backend: str,
    *,
    collection: str,
    org_id: str,
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Return per-source chunk counts from the active dense backend."""
    if backend == "pgvector":
        metadatas = _pgvector_metadatas(collection, org_id)
    elif backend == "qdrant":
        metadatas = _qdrant_metadatas(collection, org_id)
    else:
        return {}, set()
    indexed = aggregate_indexed_sources(metadatas)
    hashes = {info["doc_hash"] for info in indexed.values() if info.get("doc_hash")}
    return indexed, hashes


def dense_source_files(backend: str, *, collection: str, org_id: str) -> list[str]:
    indexed, _hashes = dense_indexed_sources(backend, collection=collection, org_id=org_id)
    return sorted(indexed)


def _pgvector_metadatas(collection: str, org_id: str) -> list[dict[str, Any]]:
    from local_rag.index.dense.pgvector_store import PgVectorDenseStore

    store = PgVectorDenseStore.from_runtime_config(org_id=org_id)
    store._collection = collection
    rows: list[dict[str, Any]] = []
    for _ids, _docs, metas in store.iter_all_chunks(org_id=org_id):
        rows.extend(meta for meta in metas if isinstance(meta, dict))
    return rows


def _qdrant_metadatas(collection: str, org_id: str) -> list[dict[str, Any]]:
    from local_rag.index.dense.qdrant_store import QdrantDenseStore

    store = QdrantDenseStore.from_runtime_config(org_id=org_id)
    store._collection = collection
    rows: list[dict[str, Any]] = []
    for _ids, _docs, metas in store.iter_all_chunks(org_id=org_id):
        rows.extend(meta for meta in metas if isinstance(meta, dict))
    return rows
