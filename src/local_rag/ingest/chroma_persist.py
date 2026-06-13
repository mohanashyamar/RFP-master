"""ChromaDB collection setup and incremental persistence."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import chromadb

from local_rag.db_crypto import collection_add_batch
from local_rag.vectorstore.chroma_load import create_collection_or_open, open_existing_collection
from local_rag.runtime_config.access import active_rag_config
from local_rag.ingest.chunking import file_hash
from local_rag.ingest.doc_enricher import enrich_chunk_payloads
from local_rag.ingest.clean_rebuild import CleanFirstGuard, prepare_clean_rebuild
from local_rag.ingest.dimension_guard import (
    assert_embedding_dimension_compatible,
    assert_embedding_model_compatible,
    collection_embedding_model,
    merge_collection_metadata,
)
from local_rag.ingest.incremental import apply_incremental_ingest
from local_rag.ingest.pipeline_log import log_step2_collection
from local_rag.logger import log


def take_clean_first_guard() -> CleanFirstGuard | None:
    """Deprecated: guards are returned from ``open_chroma_collection``."""
    return None


def _maybe_backfill_embedding_model(collection, cfg) -> None:
    if not cfg.ingest.backfill_collection_embedding_model:
        return
    if collection_embedding_model(collection):
        return
    if collection.count() <= 0:
        return
    expected = cfg.models.embedding_model
    try:
        collection.modify(metadata=merge_collection_metadata(embedding_model=expected))
        log.info(
            "Backfilled collection metadata with embedding_model=%r",
            expected,
        )
    except Exception as exc:
        log.warning(
            "Collection missing embedding_model metadata and backfill failed: %s",
            exc,
        )


def _collection_metadata() -> dict[str, str]:
    cfg = active_rag_config()
    return merge_collection_metadata(
        embedding_model=cfg.models.embedding_model,
        extra={"hnsw:space": "cosine"},
    )


def open_chroma_collection(
    *,
    clean_first: bool,
    embedding_fn,
    dry_run: bool = False,
) -> tuple[object, CleanFirstGuard | None]:
    """Return ``(collection, clean_first_guard)``; guard is set only for clean rebuilds."""
    cfg = active_rag_config()
    collection_name = cfg.active_collection_name()
    from local_rag.vectorstore.chroma_client import open_chroma_for_index

    client = open_chroma_for_index(
        tenant=cfg.active_tenant(),
        database=cfg.active_database(),
    )
    meta = _collection_metadata()
    if clean_first and not dry_run:
        from local_rag.org.context import get_active_org_id

        guard = prepare_clean_rebuild(
            client,
            collection_name,
            embedding_fn,
            db_path=cfg.active_bm25_path(),
            org_id=get_active_org_id(),
        )
        collection = create_collection_or_open(
            client,
            collection_name,
            embedding_fn=embedding_fn,
            metadata=meta,
        )
        log_step2_collection(cfg, collection, created=True)
        return collection, guard
    try:
        collection = open_existing_collection(client, collection_name, embedding_fn)
    except chromadb.errors.NotFoundError:
        collection = create_collection_or_open(
            client,
            collection_name,
            embedding_fn=embedding_fn,
            metadata=meta,
        )
        log_step2_collection(cfg, collection, created=True)
        return collection, None
    if not dry_run:
        _maybe_backfill_embedding_model(collection, cfg)
        assert_embedding_model_compatible(collection, cfg.models.embedding_model)
    log_step2_collection(cfg, collection, created=False)
    return collection, None


def ingest_parsed_file(
    collection,
    embedding_fn,
    filepath: Path,
    parsed_chunks: list[dict],
    *,
    ingested_at: str,
    staging_roots: list[Path] | None = None,
    cancel_check: Callable[[], None] | None = None,
    dry_run: bool = False,
    scope_fields: dict | None = None,
    project_id: str | None = None,
) -> tuple[int, int, int, list[str], list[str], list[str]]:
    """Enrich and incrementally persist chunks for one file."""
    if parsed_chunks:
        from local_rag.ingest.chunk_enrichers import apply_plugin_enrichers
        from local_rag.ingest.source_mtime import source_last_modified_iso

        source_mtime = source_last_modified_iso(filepath)
        if source_mtime is not None:
            parsed_chunks = [
                {**item, "source_last_modified": source_mtime}
                for item in parsed_chunks
            ]
        parsed_chunks = apply_plugin_enrichers(filepath, parsed_chunks)
        parsed_chunks = enrich_chunk_payloads(filepath, parsed_chunks)
    ingest_batch_size = active_rag_config().ingest.batch_size

    def _batch_add(coll, embed, ids, docs, metas):
        for i in range(0, len(docs), ingest_batch_size):
            if cancel_check is not None:
                cancel_check()
            collection_add_batch(
                coll,
                embed,
                ids[i : i + ingest_batch_size],
                docs[i : i + ingest_batch_size],
                metas[i : i + ingest_batch_size],
                batch_size=ingest_batch_size,
            )

    from local_rag.ingest.chunk_meta import scope_fields_for_active_project

    resolved_scope = scope_fields if scope_fields is not None else scope_fields_for_active_project()
    resolved_project_id = project_id or resolved_scope.get("project_id")

    return apply_incremental_ingest(
        collection,
        embedding_fn,
        filepath,
        parsed_chunks,
        doc_hash=file_hash(filepath),
        ingested_at=ingested_at,
        batch_add=_batch_add,
        staging_roots=staging_roots,
        cancel_check=cancel_check,
        dry_run=dry_run,
        scope_fields=resolved_scope,
        project_id=str(resolved_project_id) if resolved_project_id else None,
    )


def _enrich_chunk_batch(filepath: Path, chunks: list[dict]) -> list[dict]:
    if not chunks:
        return chunks
    from local_rag.ingest.chunk_enrichers import apply_plugin_enrichers
    from local_rag.ingest.doc_enricher import enrich_chunk_payloads
    from local_rag.ingest.source_mtime import source_last_modified_iso

    source_mtime = source_last_modified_iso(filepath)
    enriched = chunks
    if source_mtime is not None:
        enriched = [{**item, "source_last_modified": source_mtime} for item in enriched]
    enriched = apply_plugin_enrichers(filepath, enriched)
    return enrich_chunk_payloads(filepath, enriched)


def ingest_streaming_file(
    collection,
    embedding_fn,
    filepath: Path,
    chunk_iter,
    *,
    ingested_at: str,
    staging_roots: list[Path] | None = None,
    cancel_check: Callable[[], None] | None = None,
    dry_run: bool = False,
    scope_fields: dict | None = None,
    project_id: str | None = None,
) -> tuple[int, int, int, list[str], list[str], list[str]]:
    """Enrich and incrementally persist chunks from a streaming iterator."""
    from local_rag.ingest.chunking_stream import stream_window_size
    from local_rag.ingest.incremental_stream import apply_incremental_ingest_streaming

    ingest_batch_size = active_rag_config().ingest.batch_size

    def _batch_add(coll, embed, ids, docs, metas):
        for i in range(0, len(docs), ingest_batch_size):
            if cancel_check is not None:
                cancel_check()
            collection_add_batch(
                coll,
                embed,
                ids[i : i + ingest_batch_size],
                docs[i : i + ingest_batch_size],
                metas[i : i + ingest_batch_size],
                batch_size=ingest_batch_size,
            )

    from local_rag.ingest.chunk_meta import scope_fields_for_active_project

    resolved_scope = scope_fields if scope_fields is not None else scope_fields_for_active_project()
    resolved_project_id = project_id or resolved_scope.get("project_id")
    window = stream_window_size()

    def _enriched_iter():
        batch: list[dict] = []
        for chunk in chunk_iter:
            batch.append(chunk)
            if len(batch) >= window:
                yield from _enrich_chunk_batch(filepath, batch)
                batch.clear()
        if batch:
            yield from _enrich_chunk_batch(filepath, batch)

    return apply_incremental_ingest_streaming(
        collection,
        embedding_fn,
        filepath,
        _enriched_iter(),
        doc_hash=file_hash(filepath),
        ingested_at=ingested_at,
        batch_add=_batch_add,
        staging_roots=staging_roots,
        cancel_check=cancel_check,
        dry_run=dry_run,
        scope_fields=resolved_scope,
        project_id=str(resolved_project_id) if resolved_project_id else None,
        window_size=window,
    )
