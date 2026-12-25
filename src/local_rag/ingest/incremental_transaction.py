"""Atomic add-then-delete for per-file incremental Chroma writes."""

from __future__ import annotations

from typing import Any, Callable

from local_rag.logger import log


def _rollback_new_ids(collection: Any, new_ids: list[str]) -> None:
    if not new_ids:
        return
    try:
        collection.delete(ids=new_ids)
        log.info("incremental: rolled back %s newly added chunk(s)", len(new_ids))
    except Exception as exc:
        log.error("incremental: failed to roll back new chunks: %s", exc)


def commit_incremental_writes(
    collection: Any,
    embedding_fn: Any,
    *,
    source_name: str,
    ids_to_delete: list[str],
    new_ids: list[str],
    embed_texts: list[str],
    metas: list[dict],
    batch_add: Callable[..., None],
    cancel_check: Callable[[], None] | None = None,
    quota_additional_chunks: int | None = None,
) -> None:
    """
    Add new chunks first, then delete stale ones.

    On batch_add failure, remove any newly added ids. Stale chunks are not deleted
    until add succeeds, so no snapshot restore is required for the add-first path.
    """
    if cancel_check is not None:
        cancel_check()
    if not embed_texts:
        if ids_to_delete:
            collection.delete(ids=ids_to_delete)
            log.info("      %s: removed %d stale chunk(s)", source_name, len(ids_to_delete))
        return
    from local_rag.ingest.org_quota import reserve_org_chunk_quota
    from local_rag.org.context import get_active_org_id

    net_additional = (
        max(0, quota_additional_chunks)
        if quota_additional_chunks is not None
        else max(0, len(embed_texts) - len(ids_to_delete))
    )
    with reserve_org_chunk_quota(
        org_id=get_active_org_id(),
        additional_chunks=net_additional,
    ):
        try:
            batch_add(collection, embedding_fn, new_ids, embed_texts, metas)
        except BaseException:
            log.error("      %s: add failed — rolling back new chunks", source_name)
            _rollback_new_ids(collection, new_ids)
            raise
        try:
            if cancel_check is not None:
                cancel_check()
            if ids_to_delete:
                collection.delete(ids=ids_to_delete)
                log.info("      %s: removed %d stale chunk(s)", source_name, len(ids_to_delete))
        except BaseException:
            log.error(
                "      %s: cancelled or stale delete failed after add — rolling back new chunks",
                source_name,
            )
            _rollback_new_ids(collection, new_ids)
            raise
    log.info("      %s: added %d new chunk(s)", source_name, len(embed_texts))
