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

_CHUNK_ID_NAMESPACE = uuid.UUID("f47ac10b-58cc-4372-a567-0e02b2c3d479")


def deterministic_chunk_id(
    source_name: str,
    content_hash: str,
    chunk_index: int,
    *,
    org_id: str = "",
) -> str:
    oid = (org_id or "").strip()
    key = f"{oid}\0{source_name}\0{content_hash}\0{chunk_index}"
    return f"chunk_{uuid.uuid5(_CHUNK_ID_NAMESPACE, key).hex}"


def _source_where_clause(
    lookup: str,
    *,
    org_id: str | None,
    project_id: str | None,
) -> dict:
    clauses: list[dict] = [{"source": {"$eq": lookup}}]
    if org_id:
        clauses.append({"org_id": {"$eq": org_id}})
    if project_id:
        clauses.append({"project_id": {"$eq": project_id}})
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _filter_chunks_by_scope(
    ids: list[str],
    metas: list[dict],
    *,
    org_id: str | None,
    project_id: str | None,
) -> tuple[list[str], list[dict]]:
    if not org_id and not project_id:
        return ids, metas
    out_ids: list[str] = []
    out_metas: list[dict] = []
    for chunk_id, meta in zip(ids, metas):
        item = meta or {}
        if org_id and item.get("org_id") != org_id:
            continue
        if project_id and item.get("project_id") != project_id:
            continue
        out_ids.append(chunk_id)
        out_metas.append(item)
    return out_ids, out_metas


def existing_chunks_for_source(
    collection_or_store,
    source_key: str,
    *,
    org_id: str | None = None,
    project_id: str | None = None,
) -> tuple[list[str], list[dict]]:
    """Return (ids, metadatas) for chunks matching ``source_key``."""
    if hasattr(collection_or_store, "get"):
        return _legacy_existing_chunks_for_source(
            collection_or_store,
            source_key,
            org_id=org_id,
            project_id=project_id,
        )
    if hasattr(collection_or_store, "get_chunks_for_source"):
        ids, metas = collection_or_store.get_chunks_for_source(source_key)
        return _filter_chunks_by_scope(ids, metas, org_id=org_id, project_id=project_id)
    return _legacy_existing_chunks_for_source(
        collection_or_store,
        source_key,
        org_id=org_id,
        project_id=project_id,
    )


def _legacy_existing_chunks_for_source(
    collection,
    source_key: str,
    *,
    org_id: str | None = None,
    project_id: str | None = None,
) -> tuple[list[str], list[dict]]:
    all_ids: list[str] = []
    all_metas: list[dict] = []
    seen: set[str] = set()
    for lookup in source_lookup_keys(source_key):
        try:
            row = collection.get(
                where=_source_where_clause(
                    lookup,
                    org_id=org_id,
                    project_id=project_id,
                ),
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
        except Exception as exc:
            log.warning(
                "%s: tokenizer failed for chunk — including without token cap check: %s",
                source_name,
                exc,
            )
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
    index_offset: int = 0,
) -> tuple[list[str], list[dict], list[str]]:
    embed_texts: list[str] = []
    metas: list[dict] = []
    ids: list[str] = []
    for offset, item in enumerate(to_add):
        chunk_index = index_offset + offset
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
        ids.append(
            deterministic_chunk_id(
                source_name,
                str(item.get("content_hash") or ""),
                chunk_index,
                org_id=str(scope_fields.get("org_id") or ""),
            )
        )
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
    scope_fields: dict | None = None,
    project_id: str | None = None,
) -> tuple[int, int, int, list[str], list[str], list[str]]:
    """
    Diff chunks by ``content_hash`` for one source file.

    Returns:
        (added_count, deleted_count, unchanged_count, new_ids, removed_ids, errors)
    """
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

    filtered, hash_error = _filter_valid_chunks(parsed_chunks, source_name)
    if hash_error:
        errors.append(hash_error)
        if not filtered:
            return 0, 0, 0, [], [], errors
    filtered = _enforce_chunk_token_cap(filtered, source_name)

    existing_ids, existing_metas = existing_chunks_for_source(
        collection,
        source_name,
        org_id=scope_fields.get("org_id"),
        project_id=scope_fields.get("project_id"),
    )
    old_hash_to_ids = _build_hash_to_ids(existing_ids, existing_metas)

    candidate_add = _candidate_chunks_to_add(filtered, old_hash_to_ids)
    to_add = candidate_add
    new_hash_counts = Counter(
        str(item.get("content_hash"))
        for item in filtered
        if item.get("content_hash")
    )
    ids_to_delete = _ids_to_delete_for_hash_delta(old_hash_to_ids, new_hash_counts)

    unchanged = _unchanged_chunk_count(old_hash_to_ids, new_hash_counts)

    if not to_add and not ids_to_delete:
        if parsed_chunks:
            log.info("      %s: %d chunk(s) unchanged (incremental)", source_name, len(parsed_chunks))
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
    from local_rag.db.vector_db_catalog_resolve import resolve_active_vector_db_config
    from local_rag.index.registry import resolve_backend_name

    catalog_row = resolve_active_vector_db_config()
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

        return PgVectorDenseStore.from_runtime_config(catalog_row=catalog_row)
    if backend == "qdrant":
        from local_rag.index.dense.qdrant_store import QdrantDenseStore

        return QdrantDenseStore.from_runtime_config(catalog_row=catalog_row)
    return None


def _index_config_from_runtime():
    try:
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
        if manifest is not None:
            index = getattr(manifest, "index", None)
            if isinstance(index, dict):
                return index
    except Exception as exc:
        log.warning("Failed to resolve ingest index config from manifest: %s", exc)
    return None
