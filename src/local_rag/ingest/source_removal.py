"""Delete all indexed chunks for a single ingest ``source`` key."""

from __future__ import annotations

from local_rag.ingest.incremental import existing_chunks_for_source
from local_rag.logger import log


def remove_chunks_for_source(
    collection_or_store,
    source_key: str,
    *,
    org_id: str | None = None,
    project_id: str | None = None,
    embedding_fn=None,
) -> tuple[int, list[str]]:
    """Remove chunks for ``source_key``; returns ``(deleted_count, chunk_ids)``."""
    ids, _ = existing_chunks_for_source(
        collection_or_store,
        source_key,
        org_id=org_id,
        project_id=project_id,
    )
    if not ids:
        return 0, []
    from local_rag.ingest.incremental import _resolve_dense_store

    dense_store = _resolve_dense_store(collection_or_store, embedding_fn)
    if dense_store is not None:
        dense_store.delete_by_ids(ids)
    elif hasattr(collection_or_store, "delete"):
        collection_or_store.delete(ids=ids)
    else:
        log.warning("remove_chunks_for_source: no delete path for %s", source_key)
        return 0, []
    log.info("remove_chunks_for_source: removed %s chunk(s) for %s", len(ids), source_key)
    return len(ids), ids
