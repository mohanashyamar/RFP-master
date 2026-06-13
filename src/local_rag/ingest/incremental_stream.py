"""Windowed incremental ingest — flush chunks without holding full file in RAM."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

from local_rag.ingest.chunking_stream import stream_window_size
from local_rag.ingest.incremental import (
    _build_hash_to_ids,
    _build_incremental_add_batch,
    _enforce_chunk_token_cap,
    _filter_valid_chunks,
    _ids_to_delete_for_hash_delta,
    _resolve_dense_store,
    _unchanged_chunk_count,
    existing_chunks_for_source,
)
from local_rag.ingest.incremental_dense import commit_incremental_dense_writes
from local_rag.ingest.incremental_transaction import commit_incremental_writes
from local_rag.ingest.source_key import ingest_source_key
from local_rag.logger import log
from local_rag.runtime_config.access import active_rag_config


def _chunk_needs_add(
    item: dict,
    *,
    old_hash_to_ids: dict[str, list[str]],
    hash_counts: Counter[str],
) -> bool:
    digest = item.get("content_hash")
    if not digest:
        return False
    hash_counts[digest] += 1
    return (
        digest not in old_hash_to_ids
        or hash_counts[digest] > len(old_hash_to_ids.get(digest, []))
    )


def _flush_add_window(
    collection,
    embedding_fn,
    *,
    to_add: list[dict],
    source_name: str,
    file_type: str,
    doc_hash: str,
    ingested_at: str,
    scope_fields: dict,
    batch_add,
    cancel_check: Callable[[], None] | None,
    dry_run: bool,
    added_ids: list[str],
) -> int:
    if not to_add:
        return 0
    embed_texts, metas, ids = _build_incremental_add_batch(
        to_add,
        source_name=source_name,
        file_type=file_type,
        doc_hash=doc_hash,
        ingested_at=ingested_at,
        scope_fields=scope_fields,
    )
    if dry_run:
        added_ids.extend(ids)
        return len(ids)
    dense_store = _resolve_dense_store(collection, embedding_fn)
    if dense_store is not None:
        commit_incremental_dense_writes(
            dense_store,
            source_name=source_name,
            ids_to_delete=[],
            new_ids=ids,
            embed_texts=embed_texts,
            metas=metas,
            cancel_check=cancel_check,
        )
    else:
        commit_incremental_writes(
            collection,
            embedding_fn,
            source_name=source_name,
            ids_to_delete=[],
            new_ids=ids,
            embed_texts=embed_texts,
            metas=metas,
            batch_add=batch_add,
            cancel_check=cancel_check,
        )
    added_ids.extend(ids)
    return len(ids)


def apply_incremental_ingest_streaming(
    collection,
    embedding_fn,
    filepath: Path,
    chunk_iter: Iterator[dict],
    *,
    doc_hash: str,
    ingested_at: str,
    batch_add,
    staging_roots: list[Path] | None = None,
    cancel_check: Callable[[], None] | None = None,
    dry_run: bool = False,
    scope_fields: dict | None = None,
    project_id: str | None = None,
    window_size: int | None = None,
) -> tuple[int, int, int, list[str], list[str], list[str]]:
    """Incrementally persist chunks from a streaming iterator in bounded windows."""
    source_name = ingest_source_key(
        filepath,
        staging_roots=staging_roots,
        project_id=project_id,
    )
    file_type = filepath.suffix.lstrip(".")
    from local_rag.ingest.chunk_meta import scope_fields_for_active_project

    if scope_fields is None:
        scope_fields = scope_fields_for_active_project()
    errors: list[str] = []
    window = stream_window_size() if window_size is None else max(50, window_size)
    hash_counts: Counter[str] = Counter()
    pending: list[dict] = []
    added_ids: list[str] = []
    added_total = 0
    parsed_total = 0

    existing_ids, existing_metas = existing_chunks_for_source(
        collection,
        source_name,
        org_id=scope_fields.get("org_id"),
        project_id=scope_fields.get("project_id"),
    )
    old_hash_to_ids = _build_hash_to_ids(existing_ids, existing_metas)

    def _drain_pending(*, force: bool) -> None:
        nonlocal added_total, pending
        if not pending:
            return
        if not force and len(pending) < window:
            return
        filtered, hash_error = _filter_valid_chunks(pending, source_name)
        if hash_error:
            errors.append(hash_error)
        filtered = _enforce_chunk_token_cap(filtered, source_name)
        to_add = [
            item
            for item in filtered
            if _chunk_needs_add(item, old_hash_to_ids=old_hash_to_ids, hash_counts=hash_counts)
        ]
        added_total += _flush_add_window(
            collection,
            embedding_fn,
            to_add=to_add,
            source_name=source_name,
            file_type=file_type,
            doc_hash=doc_hash,
            ingested_at=ingested_at,
            scope_fields=scope_fields,
            batch_add=batch_add,
            cancel_check=cancel_check,
            dry_run=dry_run,
            added_ids=added_ids,
        )
        pending.clear()

    for chunk in chunk_iter:
        parsed_total += 1
        pending.append(chunk)
        if cancel_check is not None:
            cancel_check()
        _drain_pending(force=False)
    _drain_pending(force=True)

    ids_to_delete = _ids_to_delete_for_hash_delta(old_hash_to_ids, hash_counts)
    unchanged = _unchanged_chunk_count(old_hash_to_ids, hash_counts)

    if not added_total and not ids_to_delete:
        if parsed_total:
            log.info("      %s: %d chunk(s) unchanged (incremental stream)", source_name, parsed_total)
        return 0, 0, max(0, unchanged), added_ids, [], errors

    if dry_run:
        return added_total, len(ids_to_delete), max(0, unchanged), added_ids, ids_to_delete, errors

    if ids_to_delete:
        dense_store = _resolve_dense_store(collection, embedding_fn)
        if dense_store is not None:
            commit_incremental_dense_writes(
                dense_store,
                source_name=source_name,
                ids_to_delete=ids_to_delete,
                new_ids=[],
                embed_texts=[],
                metas=[],
                cancel_check=cancel_check,
            )
        else:
            commit_incremental_writes(
                collection,
                embedding_fn,
                source_name=source_name,
                ids_to_delete=ids_to_delete,
                new_ids=[],
                embed_texts=[],
                metas=[],
                batch_add=batch_add,
                cancel_check=cancel_check,
            )
    return added_total, len(ids_to_delete), max(0, unchanged), added_ids, ids_to_delete, errors
