"""Atomic clean-first ingest: backup collection before wipe, restore on failure."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from local_rag.logger import log
from local_rag.vectorstore.chroma_load import (
    create_collection_or_open,
    open_existing_collection,
)

BACKUP_SUFFIX = "__pre_clean_backup"
HNSW_SPACE_KEY = "hnsw:space"
HNSW_SPACE_VALUE = "cosine"
_COPY_BATCH = 500


@dataclass
class CleanFirstGuard:
    """Tracks a pre-clean backup so ingest can roll back on failure."""

    client: Any
    collection_name: str
    backup_name: str
    had_prior_data: bool = False
    db_path: Path | None = None

    def rollback(self, embedding_fn: Any) -> None:
        if not self.had_prior_data:
            return
        log.warning(
            "Ingest failed after clean_first; restoring collection %r from backup %r",
            self.collection_name,
            self.backup_name,
        )
        try:
            self.client.delete_collection(self.collection_name)
        except Exception as exc:
            log.error("clean_first rollback: delete partial collection: %s", exc)
        try:
            backup = open_existing_collection(
                self.client,
                self.backup_name,
                embedding_fn,
            )
        except Exception as exc:
            log.error("clean_first rollback: backup missing: %s", exc)
            return
        from local_rag.ingest.dimension_guard import collection_embedding_model, merge_collection_metadata

        stored_model = collection_embedding_model(backup) or ""
        meta = (
            merge_collection_metadata(
                embedding_model=stored_model,
                extra={HNSW_SPACE_KEY: HNSW_SPACE_VALUE},
            )
            if stored_model
            else {HNSW_SPACE_KEY: HNSW_SPACE_VALUE}
        )
        restored = create_collection_or_open(
            self.client,
            self.collection_name,
            embedding_fn=embedding_fn,
            metadata=meta,
        )
        _copy_collection_pages(backup, restored)
        try:
            self.client.delete_collection(self.backup_name)
        except Exception:
            pass
        log.info("clean_first rollback completed for %r", self.collection_name)
        self._rebuild_bm25(restored)

    def _rebuild_bm25(self, collection: Any) -> None:
        if self.db_path is None:
            return
        try:
            from local_rag.index.bm25_store import rebuild_bm25_from_collection
            rebuild_bm25_from_collection(collection, db_path=self.db_path)
            log.info("clean_first rollback: BM25 index rebuilt from restored collection")
        except Exception as exc:
            log.error("clean_first rollback: BM25 rebuild failed: %s", exc)

    def discard_backup(self) -> None:
        if not self.had_prior_data:
            return
        try:
            self.client.delete_collection(self.backup_name)
        except Exception as exc:
            log.warning("clean_first: could not remove backup %r: %s", self.backup_name, exc)


def _copy_collection_pages(source: Any, target: Any) -> None:
    """Copy collection in pages (documents + metadatas only; target re-embeds on add)."""
    offset = 0
    while True:
        batch = source.get(
            include=["documents", "metadatas"],
            limit=_COPY_BATCH,
            offset=offset,
        )
        ids = list(batch.get("ids") or [])
        if not ids:
            break
        target.add(
            ids=ids,
            documents=batch.get("documents"),
            metadatas=batch.get("metadatas"),
        )
        offset += len(ids)


def _copy_collection_to_backup(
    client: Any,
    *,
    source_name: str,
    backup_name: str,
    embedding_fn: Any,
) -> bool:
    try:
        client.delete_collection(backup_name)
    except Exception:
        pass
    try:
        source = open_existing_collection(client, source_name, embedding_fn)
    except Exception:
        return False
    if source.count() == 0:
        return False
    from local_rag.ingest.dimension_guard import collection_embedding_model, merge_collection_metadata

    stored_model = collection_embedding_model(source) or ""
    meta = (
        merge_collection_metadata(
            embedding_model=stored_model,
            extra={HNSW_SPACE_KEY: HNSW_SPACE_VALUE},
        )
        if stored_model
        else {HNSW_SPACE_KEY: HNSW_SPACE_VALUE}
    )
    backup = create_collection_or_open(
        client,
        backup_name,
        embedding_fn=embedding_fn,
        metadata=meta,
    )
    _copy_collection_pages(source, backup)
    return True


def prepare_clean_rebuild(
    client: Any,
    collection_name: str,
    embedding_fn: Any,
    *,
    db_path: Path | None = None,
    org_id: str | None = None,
) -> CleanFirstGuard:
    """Backup existing collection (if any), then delete and return a guard for rollback."""
    import os

    skip_backup = False
    max_chunks = int(os.getenv("CLEAN_REBUILD_MAX_CHUNKS", "0") or "0")
    if max_chunks > 0:
        try:
            coll = open_existing_collection(client, collection_name, embedding_fn)
            if int(coll.count()) > max_chunks:
                skip_backup = True
                log.warning(
                    "Skipping clean_first backup: collection has %s chunks (> %s)",
                    coll.count(),
                    max_chunks,
                )
        except Exception:
            pass
    oid = (org_id or "").strip()
    scoped_prefix = f"{oid}__" if oid else ""
    backup_name = f"{scoped_prefix}{collection_name}{BACKUP_SUFFIX}"
    had_prior = False
    if not skip_backup:
        had_prior = _copy_collection_to_backup(
            client,
            source_name=collection_name,
            backup_name=backup_name,
            embedding_fn=embedding_fn,
        )
    try:
        client.delete_collection(collection_name)
        from local_rag.runtime_config.access import active_rag_config
        from local_rag.ingest.pipeline_log import log_step2_collection

        log_step2_collection(active_rag_config(), None, cleared=True)
    except Exception as exc:
        if had_prior:
            try:
                client.delete_collection(backup_name)
            except Exception:
                pass
        raise RuntimeError(f"clean_first failed to delete collection {collection_name!r}: {exc}") from exc
    return CleanFirstGuard(
        client=client,
        collection_name=collection_name,
        backup_name=backup_name,
        had_prior_data=had_prior,
        db_path=db_path,
    )
