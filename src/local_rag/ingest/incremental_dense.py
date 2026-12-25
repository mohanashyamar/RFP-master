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
    quota_additional_chunks: int | None = None,
) -> None:
    """Add new chunks first, then delete stale ones."""
    if cancel_check is not None:
        cancel_check()
    if not embed_texts:
        if ids_to_delete:
            store.delete_by_ids(ids_to_delete)
            log.info("      %s: removed %s stale chunk(s)", source_name, len(ids_to_delete))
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
            store.upsert_batch(new_ids, embed_texts, metas)
        except BaseException:
            log.error("      %s: add failed — rolling back new chunks", source_name)
            if new_ids:
                store.delete_by_ids(new_ids)
            raise
        try:
            if cancel_check is not None:
                cancel_check()
            if ids_to_delete:
                store.delete_by_ids(ids_to_delete)
                log.info("      %s: removed %s stale chunk(s)", source_name, len(ids_to_delete))
        except BaseException:
            if new_ids:
                log.error(
                    "      %s: cancelled or delete failed after add — rolling back new chunks",
                    source_name,
                )
                store.delete_by_ids(new_ids)
            raise
    log.info("      %s: added %s new chunk(s)", source_name, len(embed_texts))
