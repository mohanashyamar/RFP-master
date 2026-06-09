"""Chunk-level incremental ingest (content_hash diff per source file)."""

from __future__ import annotations

import uuid
from collections import Counter
from pathlib import Path
from typing import Callable

from local_rag.ingest.chunk_meta import chunk_item_to_index_meta
from local_rag.ingest.incremental_dense import commit_incremental_dense_writes
from local_rag.ingest.incremental_transaction import commit_incremental_writes
from local_rag.ingest.source_key import ingest_source_key, source_lookup_keys
from local_rag.logger import log
from local_rag.runtime_config.access import active_rag_config


def existing_chunks_for_source(collection_or_store, source_key: str) -> tuple[list[str], list[dict]]:
    """Return (ids, metadatas) for chunks matching ``source_key``."""
    if hasattr(collection_or_store, "get_chunks_for_source"):
        return collection_or_store.get_chunks_for_source(source_key)
    return _legacy_existing_chunks_for_source(collection_or_store, source_key)


def _legacy_existing_chunks_for_source(collection, source_key: str) -> tuple[list[str], list[dict]]:
    all_ids: list[str] = []
    all_metas: list[dict] = []
    seen: set[str] = set()
    for lookup in source_lookup_keys(source_key):
        try:
            row = collection.get(
                where={"source": {"$eq": lookup}},
                include=["metadatas"],
            )
        except Exception as exc:
            log.warning("existing_chunks_for_source failed for %s: %s", lookup, exc)
            continue
        for chunk_id, meta in zip(row.get("ids") or [], row.get("metadatas") or []):
            if chunk_id and chunk_id not in seen:
                seen.add(chunk_id)
                all_ids.append(chunk_id)
                all_metas.append(meta or {})
    return all_ids, all_metas


def _count_missing_content_hash(parsed_chunks: list[dict]) -> int:
    return sum(1 for item in parsed_chunks if not item.get("content_hash"))


def _filter_valid_chunks(
    parsed_chunks: list[dict],
    source_name: str,
) -> tuple[list[dict], str | None]:
    ingest_cfg = active_rag_config().ingest
    missing = _count_missing_content_hash(parsed_chunks)
    if missing <= 0:
        valid = [item for item in parsed_chunks if (item.get("embed_text") or "").strip()]
        empty_skipped = len(parsed_chunks) - len(valid) - missing
        if empty_skipped > 0:
            log.warning(
                "%s: skipped %s chunk(s) with empty embed_text",
                source_name,
                empty_skipped,
            )
        return valid, None
    message = f"{source_name}: {missing} chunk(s) missing content_hash"
    log.warning(message)
    if ingest_cfg.reject_chunks_without_hash:
        return [], message
    valid = [
        item for item in parsed_chunks
        if item.get("content_hash") and (item.get("embed_text") or "").strip()
    ]
    return valid, None


def _enforce_chunk_token_cap(items: list[dict], source_name: str) -> list[dict]:
    ingest_cfg = active_rag_config().ingest
    max_tokens = ingest_cfg.max_chunk_embed_tokens or ingest_cfg.chunk_size_tokens
    if max_tokens <= 0:
        return items
    from local_rag.ingest.chunking_helpers import make_token_splitter
    splitter = make_token_splitter()
    kept: list[dict] = []
    for item in items:
        text = (item.get("embed_text") or "").strip()
        if not text:
            continue
        try:
            token_count = len(splitter.split_text(text))
        except Exception:
            kept.append(item)
            continue
        if token_count <= max_tokens:
            kept.append(item)
        else:
            log.warning(
                "%s: skipped chunk exceeding %s embed tokens (%s tokens)",
                source_name,
                max_tokens,
                token_count,
            )
    return kept


def _build_hash_to_ids(existing_ids: list[str], existing_metas: list[dict]) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for chunk_id, meta in zip(existing_ids, existing_metas):
        digest = (meta or {}).get("content_hash")
        if digest and chunk_id:
            mapping.setdefault(str(digest), []).append(chunk_id)
    return mapping


def _candidate_chunks_to_add(
    filtered: list[dict],
    old_hash_to_ids: dict[str, list[str]],
) -> list[dict]:
    new_hash_counts: Counter[str] = Counter()
    candidate_add: list[dict] = []
    for item in filtered:
        digest = item.get("content_hash")
        if not digest:
            continue
        new_hash_counts[digest] += 1
        if digest not in old_hash_to_ids or new_hash_counts[digest] > len(old_hash_to_ids.get(digest, [])):
            candidate_add.append(item)
    return candidate_add


def _ids_to_delete_for_hash_delta(
    old_hash_to_ids: dict[str, list[str]],
    new_hash_counts: Counter[str],
) -> list[str]:
    ids_to_delete: list[str] = []
    for digest, chunk_ids in old_hash_to_ids.items():
        if digest not in new_hash_counts:
            ids_to_delete.extend(chunk_ids)
            continue
        keep_count = new_hash_counts[digest]
        if len(chunk_ids) > keep_count:
            ids_to_delete.extend(chunk_ids[keep_count:])
    return ids_to_delete


def _unchanged_chunk_count(
    old_hash_to_ids: dict[str, list[str]],
    new_hash_counts: Counter[str],
) -> int:
    return sum(
        min(len(chunk_ids), new_hash_counts.get(digest, 0))
        for digest, chunk_ids in old_hash_to_ids.items()
        if digest in new_hash_counts
    )


def _build_incremental_add_batch(
    to_add: list[dict],
    *,
    source_name: str,
    file_type: str,
    doc_hash: str,
    ingested_at: str,
    scope_fields: dict,
) -> tuple[list[str], list[str], list[dict], list[str]]:
    embed_texts: list[str] = []
    metas: list[dict] = []
    ids: list[str] = []
    for chunk_index, item in enumerate(to_add):
        embed_texts.append(item["embed_text"])
        metas.append(
            chunk_item_to_index_meta(
                item,
                source=source_name,
                file_type=file_type,
                doc_hash=doc_hash,
                ingested_at=ingested_at,
                chunk_index=chunk_index,
                scope_fields=scope_fields,
            )
        )
        ids.append(f"chunk_{uuid.uuid4().hex}")
    return embed_texts, metas, ids


def _dedupe_to_add(items: list[dict]) -> list[dict]:
    seen_hashes: set[str] = set()
    deduped: list[dict] = []
    for item in items:
        digest = item.get("content_hash")
        if not digest or digest in seen_hashes:
            continue
        seen_hashes.add(digest)
        deduped.append(item)
    return deduped


def apply_incremental_ingest(
    collection,
    embedding_fn,
    filepath: Path,
    parsed_chunks: list[dict],
    *,
    doc_hash: str,
    ingested_at: str,
    batch_add,
    staging_roots: list[Path] | None = None,
    cancel_check: Callable[[], None] | None = None,
    dry_run: bool = False,
) -> tuple[int, int, int, list[str], list[str], list[str]]:
    """
    Diff chunks by ``content_hash`` for one source file.

    Returns:
        (added_count, deleted_count, unchanged_count, new_ids, removed_ids, errors)
    """
    source_name = ingest_source_key(filepath, staging_roots=staging_roots)
    file_type = filepath.suffix.lstrip(".")
    from local_rag.ingest.chunk_meta import scope_fields_for_active_project

    scope_fields = scope_fields_for_active_project()
    errors: list[str] = []

    filtered, hash_error = _filter_valid_chunks(parsed_chunks, source_name)
    if hash_error:
        errors.append(hash_error)
        if not filtered:
            return 0, 0, 0, [], [], errors
    filtered = _enforce_chunk_token_cap(filtered, source_name)

    existing_ids, existing_metas = existing_chunks_for_source(collection, source_name)
    old_hash_to_ids = _build_hash_to_ids(existing_ids, existing_metas)

    candidate_add = _candidate_chunks_to_add(filtered, old_hash_to_ids)
    to_add = _dedupe_to_add(candidate_add)
    new_hash_counts = Counter(
        str(item.get("content_hash"))
        for item in filtered
        if item.get("content_hash")
    )
    ids_to_delete = _ids_to_delete_for_hash_delta(old_hash_to_ids, new_hash_counts)

    unchanged = _unchanged_chunk_count(old_hash_to_ids, new_hash_counts)

    if not to_add and not ids_to_delete:
        if parsed_chunks:
            log.info(f"      {source_name}: {len(parsed_chunks)} chunk(s) unchanged (incremental)")
        return 0, 0, max(0, unchanged), [], [], errors

    embed_texts, metas, ids = _build_incremental_add_batch(
        to_add,
        source_name=source_name,
        file_type=file_type,
        doc_hash=doc_hash,
        ingested_at=ingested_at,
        scope_fields=scope_fields,
    )

    if dry_run:
        return len(embed_texts), len(ids_to_delete), max(0, unchanged), ids, ids_to_delete, errors

    dense_store = _resolve_dense_store(collection, embedding_fn)
    if dense_store is not None:
        commit_incremental_dense_writes(
            dense_store,
            source_name=source_name,
            ids_to_delete=ids_to_delete,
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
            ids_to_delete=ids_to_delete,
            new_ids=ids,
            embed_texts=embed_texts,
            metas=metas,
            batch_add=batch_add,
            cancel_check=cancel_check,
        )
    return len(embed_texts), len(ids_to_delete), max(0, unchanged), ids, ids_to_delete, errors


def _resolve_dense_store(collection, embedding_fn):
    from local_rag.index.registry import resolve_backend_name

    backend = resolve_backend_name(_index_config_from_runtime())
    if backend == "chroma":
        if embedding_fn is None:
            return None
        from local_rag.index.dense.chroma_store import ChromaDenseStore

        return ChromaDenseStore(
            collection,
            embed_query=lambda texts: embedding_fn(texts),
            embed_documents=embedding_fn,
        )
    if backend == "pgvector":
        from local_rag.index.dense.pgvector_store import PgVectorDenseStore

        return PgVectorDenseStore.from_runtime_config()
    if backend == "qdrant":
        from local_rag.index.dense.qdrant_store import QdrantDenseStore

        return QdrantDenseStore.from_runtime_config()
    return None


def _index_config_from_runtime():
    try:
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
        if manifest is not None:
            index = getattr(manifest, "index", None)
            if isinstance(index, dict):
                return index
    except Exception:
        pass
    return None
