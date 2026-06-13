"""Dual-collection re-embedding migration for Chroma backends."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.ingest.clean_rebuild import _copy_collection_pages
from local_rag.logger import log
from local_rag.vectorstore.chroma_load import create_collection_or_open, open_existing_collection
from local_rag.vectorstore.revision import bump_kb_revision_marker

SHADOW_SUFFIX = "_v2"


def shadow_collection_name(collection_name: str) -> str:
    base = (collection_name or "").strip()
    if base.endswith(SHADOW_SUFFIX):
        return base
    return f"{base}{SHADOW_SUFFIX}"


@dataclass(frozen=True)
class ReembedMigrationState:
    active_collection: str
    shadow_collection: str
    shadow_count: int


def prepare_shadow_collection(
    client: Any,
    *,
    collection_name: str,
    embedding_fn: Any,
    metadata: dict[str, str],
) -> str:
    """Create (or recreate) an empty shadow collection for re-embedding."""
    shadow = shadow_collection_name(collection_name)
    try:
        client.delete_collection(shadow)
    except Exception:
        pass
    create_collection_or_open(
        client,
        shadow,
        embedding_fn=embedding_fn,
        metadata=metadata,
    )
    log.info("Prepared shadow collection %r for re-embedding", shadow)
    return shadow


def _promote_collection_with_embeddings(source: Any, target: Any) -> None:
    offset = 0
    batch_size = 500
    while True:
        batch = source.get(
            include=["documents", "metadatas", "embeddings"],
            limit=batch_size,
            offset=offset,
        )
        ids = list(batch.get("ids") or [])
        if not ids:
            break
        kwargs = {
            "ids": ids,
            "documents": batch.get("documents"),
            "metadatas": batch.get("metadatas"),
        }
        embeddings = batch.get("embeddings")
        if embeddings:
            kwargs["embeddings"] = embeddings
        target.add(**kwargs)
        offset += len(ids)


def promote_shadow_collection(
    client: Any,
    *,
    collection_name: str,
    embedding_fn: Any,
    metadata: dict[str, str],
) -> ReembedMigrationState:
    """Atomically promote shadow collection to active and bump KB epoch."""
    shadow = shadow_collection_name(collection_name)
    shadow_col = open_existing_collection(client, shadow, embedding_fn)
    shadow_count = int(shadow_col.count())
    if shadow_count <= 0:
        raise RuntimeError(f"Shadow collection {shadow!r} is empty — run ingest into shadow first.")
    try:
        client.delete_collection(collection_name)
    except Exception:
        pass
    active = create_collection_or_open(
        client,
        collection_name,
        embedding_fn=embedding_fn,
        metadata=metadata,
    )
    _promote_collection_with_embeddings(shadow_col, active)
    try:
        client.delete_collection(shadow)
    except Exception as exc:
        log.warning("Could not delete shadow collection %r after promote: %s", shadow, exc)
    bump_kb_revision_marker()
    log.info("Promoted shadow collection %r -> %r (%s chunks)", shadow, collection_name, shadow_count)
    try:
        from local_rag import config
        from local_rag.ingest.bm25_rebuild import rebuild_bm25_after_ingest

        bm25_ready, bm25_ms = rebuild_bm25_after_ingest(
            active,
            clean_first=True,
            added_chunk_ids=[],
            deleted_chunk_ids=[],
            db_path=config.active_bm25_path(),
        )
        log.info(
            "BM25 rebuild after re-embed promote ready=%s elapsed_ms=%.0f",
            bm25_ready,
            bm25_ms,
        )
    except Exception as exc:
        log.warning("BM25 rebuild after re-embed promote failed: %s", exc)
    return ReembedMigrationState(
        active_collection=collection_name,
        shadow_collection=shadow,
        shadow_count=shadow_count,
    )
