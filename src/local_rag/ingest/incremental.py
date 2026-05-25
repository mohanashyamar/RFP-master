"""Chunk-level incremental ingest (content_hash diff per source file)."""

from __future__ import annotations

import uuid
from pathlib import Path

from local_rag.ingest.chunk_meta import chunk_item_to_chroma_meta
from local_rag.ingest.corpus_tags import load_corpus_tags, merge_corpus_tags_into_meta
from local_rag.logger import log


def existing_chunks_for_source(collection, source_name: str) -> tuple[list[str], list[dict]]:
    """Return (ids, metadatas) for all chunks with ``metadata.source == source_name``."""
    try:
        row = collection.get(
            where={"source": {"$eq": source_name}},
            include=["metadatas"],
        )
    except Exception as exc:
        log.warning("existing_chunks_for_source failed for %s: %s", source_name, exc)
        return [], []
    ids = list(row.get("ids") or [])
    metas = list(row.get("metadatas") or [])
    return ids, metas


def apply_incremental_ingest(
    collection,
    embedding_fn,
    filepath: Path,
    parsed_chunks: list[dict],
    *,
    doc_hash: str,
    ingested_at: str,
    batch_add,
) -> tuple[int, int, int]:
    """
    Diff chunks by ``content_hash`` for one source file.

    Returns:
        (added_count, deleted_count, unchanged_count)
    """
    source_name = filepath.name
    file_type = filepath.suffix.lstrip(".")
    corpus_tags = load_corpus_tags()

    existing_ids, existing_metas = existing_chunks_for_source(collection, source_name)
    old_hash_to_id: dict[str, str] = {}
    for chunk_id, meta in zip(existing_ids, existing_metas):
        digest = (meta or {}).get("content_hash")
        if digest and chunk_id:
            old_hash_to_id[str(digest)] = chunk_id

    new_hashes: set[str] = set()
    to_add: list[dict] = []
    for item in parsed_chunks:
        digest = item.get("content_hash")
        if not digest:
            continue
        new_hashes.add(digest)
        if digest not in old_hash_to_id:
            to_add.append(item)

    ids_to_delete = [
        chunk_id
        for digest, chunk_id in old_hash_to_id.items()
        if digest not in new_hashes
    ]
    unchanged = len(old_hash_to_id) - len(ids_to_delete)

    if not to_add and not ids_to_delete:
        if parsed_chunks:
            log.info(f"      {source_name}: {len(parsed_chunks)} chunk(s) unchanged (incremental)")
        return 0, 0, max(0, unchanged)

    embed_texts: list[str] = []
    metas: list[dict] = []
    ids: list[str] = []
    for chunk_index, item in enumerate(to_add):
        embed_texts.append(item["embed_text"])
        meta_row = chunk_item_to_chroma_meta(
            item,
            source=source_name,
            file_type=file_type,
            doc_hash=doc_hash,
            ingested_at=ingested_at,
            chunk_index=chunk_index,
        )
        merge_corpus_tags_into_meta(meta_row, corpus_tags)
        metas.append(meta_row)
        ids.append(f"chunk_{uuid.uuid4().hex}")

    if embed_texts:
        try:
            batch_add(collection, embedding_fn, ids, embed_texts, metas)
        except Exception:
            log.error(f"      {source_name}: add failed — stale chunks not deleted")
            raise
        log.info(f"      {source_name}: added {len(embed_texts)} new chunk(s)")

    if ids_to_delete:
        collection.delete(ids=ids_to_delete)
        log.info(f"      {source_name}: removed {len(ids_to_delete)} stale chunk(s)")

    return len(embed_texts), len(ids_to_delete), max(0, unchanged)
