"""Dense vector index writes/deletes for connector-synced documents."""

from __future__ import annotations

import os
from typing import Any

from local_rag.logger import log


class ConnectorDenseIndexError(RuntimeError):
    """Raised when the configured dense vector store cannot be updated."""


def _backend_configured(backend: str) -> bool:
    if backend == "chroma":
        return bool(os.getenv("CHROMA_HOST", "").strip())
    if backend == "pgvector":
        from local_rag.db.pgvector_pool import is_pgvector_dsn_configured

        return bool(is_pgvector_dsn_configured())
    if backend == "qdrant":
        return bool(os.getenv("QDRANT_URL", "").strip())
    return False


def _open_store(org_id: str, project_id: str) -> Any | None:
    from local_rag.index.dense.project_store import open_dense_store_for_project, resolve_project_index

    backend, collection, index = resolve_project_index(project_id)
    if not _backend_configured(backend):
        log.info(
            "connector sync: dense backend %s not configured; BM25-only indexing project_id=%s",
            backend,
            project_id,
        )
        return None
    if backend in {"pgvector", "qdrant"}:
        store = open_dense_store_for_project(backend, collection=collection, org_id=org_id)
        if store is None:
            raise ConnectorDenseIndexError(f"Dense store for backend {backend!r} is unavailable.")
        return store
    if backend != "chroma":
        raise ConnectorDenseIndexError(f"Unsupported dense backend {backend!r} for connector sync.")

    from local_rag.index.dense.factory import dense_store_from_chroma_collection
    from local_rag.org.storage import org_database, org_tenant
    from local_rag.vectorstore.chroma_client import create_chroma_client

    tenant = str(index.get("tenant", "") or "").strip() or org_tenant(org_id)
    database = str(index.get("database", "") or "").strip() or org_database(org_id)
    client = create_chroma_client(tenant=tenant, database=database)
    coll = client.get_or_create_collection(name=collection)
    embed_fn = _chroma_embed_documents()
    return dense_store_from_chroma_collection(coll, embed_query=embed_fn, embed_documents=embed_fn)


def _chroma_embed_documents():
    from local_rag.vectorstore.cache import get_db

    manager = get_db()
    embed = getattr(manager, "_embed_fn_doc", None) or getattr(manager, "_embed_fn_query", None)
    if embed is None:
        raise ConnectorDenseIndexError("Embedding function unavailable for connector dense indexing.")
    return embed


def _sanitize_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in meta.items():
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            clean[str(key)] = value
        else:
            clean[str(key)] = str(value)
    return clean


def apply_dense_upsert_and_deletes(
    *,
    org_id: str,
    project_id: str,
    removed_doc_names: set[str],
    added_rows: list[tuple[str, str, dict[str, Any]]],
) -> int:
    """Mirror connector BM25 changes into the project's dense store.

    Removes every chunk whose ``source`` is in ``removed_doc_names`` (deleted or
    replaced documents), then upserts ``added_rows``. Returns deleted chunk count.
    No-op when the dense backend is not configured in this environment.
    """
    if not removed_doc_names and not added_rows:
        return 0
    store = _open_store(org_id, project_id)
    if store is None:
        return 0
    deleted = 0
    for source in sorted(removed_doc_names):
        try:
            deleted += int(store.delete_by_source(source, org_id=org_id) or 0)
        except TypeError:
            deleted += int(store.delete_by_source(source) or 0)
    if added_rows:
        store.upsert_batch(
            [row[0] for row in added_rows],
            [row[1] for row in added_rows],
            [_sanitize_metadata(row[2]) for row in added_rows],
        )
    try:
        from local_rag.index.cache_invalidation import invalidate_kb_caches

        invalidate_kb_caches(project_id=project_id)
    except Exception as exc:  # cache invalidation must not fail the sync
        log.debug("connector sync cache invalidation skipped: %s", exc)
    return deleted
