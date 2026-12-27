"""Dense vector index writes/deletes for connector-synced documents."""

from __future__ import annotations

import os
from typing import Any

from local_rag.logger import log

_DENSE_UPSERT_BATCH_SIZE = 128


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
        from local_rag.ingest.dimension_guard import assert_dense_store_dimension_compatible

        store = open_dense_store_for_project(backend, collection=collection, org_id=org_id)
        if store is None:
            raise ConnectorDenseIndexError(f"Dense store for backend {backend!r} is unavailable.")
        assert_dense_store_dimension_compatible(store)
        return store
    if backend != "chroma":
        raise ConnectorDenseIndexError(f"Unsupported dense backend {backend!r} for connector sync.")

    from local_rag.index.dense.factory import dense_store_from_chroma_collection
    from local_rag.ingest.dimension_guard import assert_embedding_dimension_compatible
    from local_rag.org.storage import org_database, org_tenant
    from local_rag.vectorstore.chroma_client import create_chroma_client

    tenant = str(index.get("tenant", "") or "").strip() or org_tenant(org_id)
    database = str(index.get("database", "") or "").strip() or org_database(org_id)
    client = create_chroma_client(tenant=tenant, database=database)
    coll = client.get_or_create_collection(name=collection)
    embed_fn = _chroma_embed_documents()
    assert_embedding_dimension_compatible(coll, embed_fn)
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


def _try_existing_ids_for_source(store: Any, source: str, *, org_id: str) -> list[str] | None:
    getter = getattr(store, "get_chunks_for_source", None)
    if not callable(getter):
        return None
    try:
        res = getter(source, org_id=org_id)
    except TypeError:
        res = getter(source)
    if isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], list):
        return [str(cid) for cid in res[0]]
    return None


def _delete_source(store: Any, source: str, *, org_id: str) -> int:
    try:
        return int(store.delete_by_source(source, org_id=org_id) or 0)
    except TypeError:
        return int(store.delete_by_source(source) or 0)


def _rollback_ids(store: Any, ids: list[str], *, org_id: str) -> None:
    if not ids:
        return
    try:
        try:
            store.delete_by_ids(ids, org_id=org_id)
        except TypeError:
            store.delete_by_ids(ids)
    except Exception as exc:
        log.warning("connector sync: failed to roll back %d dense chunk(s): %s", len(ids), exc)


def apply_dense_upsert_and_deletes(
    *,
    org_id: str,
    project_id: str,
    removed_doc_names: set[str],
    added_rows: list[tuple[str, str, dict[str, Any]]],
) -> int:
    """Mirror connector BM25 changes into the project dense store (add-then-delete, batched)."""
    if not removed_doc_names and not added_rows:
        return 0
    store = _open_store(org_id, project_id)
    if store is None:
        return 0

    added_sources = {str((row[2] or {}).get("source") or "") for row in added_rows}
    new_id_set = {row[0] for row in added_rows}
    stale_ids_by_source: dict[str, list[str]] = {}
    fallback_delete_sources: list[str] = []
    for source in sorted(removed_doc_names):
        if source in added_sources:
            existing_ids = _try_existing_ids_for_source(store, source, org_id=org_id)
            if existing_ids is not None:
                stale_ids_by_source[source] = [cid for cid in existing_ids if cid not in new_id_set]
                continue
        fallback_delete_sources.append(source)

    deleted = 0
    # Delete fallback sources BEFORE upserting so newly upserted chunks for the same source are never deleted.
    for source in fallback_delete_sources:
        deleted += _delete_source(store, source, org_id=org_id)

    upserted_ids: list[str] = []
    if added_rows:
        from local_rag.ingest.org_quota import reserve_org_chunk_quota

        reclaimed = sum(len(ids) for ids in stale_ids_by_source.values())
        net_additional = max(0, len(added_rows) - reclaimed)
        with reserve_org_chunk_quota(org_id=org_id, additional_chunks=net_additional):
            try:
                for start in range(0, len(added_rows), _DENSE_UPSERT_BATCH_SIZE):
                    batch = added_rows[start : start + _DENSE_UPSERT_BATCH_SIZE]
                    batch_ids = [row[0] for row in batch]
                    store.upsert_batch(
                        batch_ids,
                        [row[1] for row in batch],
                        [_sanitize_metadata(row[2]) for row in batch],
                    )
                    upserted_ids.extend(batch_ids)
            except BaseException:
                _rollback_ids(store, upserted_ids, org_id=org_id)
                raise

    for stale_ids in stale_ids_by_source.values():
        if not stale_ids:
            continue
        try:
            store.delete_by_ids(stale_ids, org_id=org_id)
        except TypeError:
            store.delete_by_ids(stale_ids)
        deleted += len(stale_ids)

    try:
        from local_rag.index.cache_invalidation import invalidate_kb_caches
        from local_rag.vectorstore.revision import bump_kb_revision_marker

        bump_kb_revision_marker()
        invalidate_kb_caches(project_id=project_id)
    except Exception as exc:  # cache invalidation must not fail the sync
        log.debug("connector sync cache invalidation skipped: %s", exc)
    return deleted


def rollback_dense_rows(
    *,
    org_id: str,
    project_id: str,
    added_rows: list[tuple[str, str, dict[str, Any]]],
) -> None:
    """Best-effort compensating delete when BM25 write fails after dense upsert succeeded."""
    if not added_rows:
        return
    try:
        store = _open_store(org_id, project_id)
        if store is None:
            return
        _rollback_ids(store, [row[0] for row in added_rows], org_id=org_id)
    except Exception as exc:
        log.warning("connector sync: compensating dense rollback failed: %s", exc)
