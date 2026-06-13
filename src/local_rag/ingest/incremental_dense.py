"""Commit incremental dense writes through DenseVectorStore."""

from __future__ import annotations

from typing import Callable

from local_rag.contracts.dense_store import DenseVectorStore
from local_rag.logger import log


def commit_incremental_dense_writes(
    store: DenseVectorStore,
    *,
    source_name: str,
    ids_to_delete: list[str],
    new_ids: list[str],
    embed_texts: list[str],
    metas: list[dict],
    cancel_check: Callable[[], None] | None = None,
) -> None:
    """Add new chunks first, then delete stale ones."""
    if cancel_check is not None:
        cancel_check()
    if not embed_texts:
        if ids_to_delete:
            store.delete_by_ids(ids_to_delete)
            log.info("      %s: removed %s stale chunk(s)", source_name, len(ids_to_delete))
        return
    from local_rag.org.context import get_active_org_id
    from local_rag.ingest.org_quota import assert_org_chunk_quota_headroom

    assert_org_chunk_quota_headroom(
        org_id=get_active_org_id(),
        additional_chunks=len(embed_texts),
    )
    try:
        store.upsert_batch(new_ids, embed_texts, metas)
    except Exception:
        log.error("      %s: add failed — rolling back new chunks", source_name)
        store.delete_by_ids(new_ids)
        raise
    if cancel_check is not None:
        cancel_check()
    if ids_to_delete:
        try:
            store.delete_by_ids(ids_to_delete)
        except Exception:
            if new_ids:
                log.error("      %s: delete failed — rolling back new chunks", source_name)
                store.delete_by_ids(new_ids)
            raise
        log.info("      %s: removed %s stale chunk(s)", source_name, len(ids_to_delete))
    log.info("      %s: added %s new chunk(s)", source_name, len(embed_texts))
