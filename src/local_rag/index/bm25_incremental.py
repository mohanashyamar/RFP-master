"""Incremental BM25 sidecar updates after partial Chroma ingest."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from local_rag.db_crypto import decrypt_documents_batch, decrypt_metadata, prepare_storage_batch
from local_rag.index.bm25_store import (
    _write_json_corpus,
    _bm25_paths,
    load_bm25_payload,
)
from local_rag.index.types import tokenize_for_bm25
from local_rag.logger import log


def try_incremental_bm25_update(
    collection: Any,
    *,
    db_path: Path,
    added_ids: list[str],
    deleted_ids: list[str],
) -> bool:
    """
  Update BM25 JSON sidecar using chunk id deltas only.

  Returns True when incremental update succeeded; False when caller should full rebuild.
    """
    json_path, _ = _bm25_paths(db_path)
    if not json_path.is_file():
        return False
    payload = load_bm25_payload(db_path)
    if payload is None:
        return False
    ids = list(payload.get("ids") or [])
    documents = list(payload.get("documents") or [])
    metadatas = list(payload.get("metadatas") or [])
    if len(ids) != len(documents) or len(ids) != len(metadatas):
        return False
    if not ids and not added_ids:
        return False
    deleted_set = set(deleted_ids)
    if deleted_set:
        kept: list[tuple[str, str, dict]] = []
        for chunk_id, doc, meta in zip(ids, documents, metadatas):
            if chunk_id not in deleted_set:
                kept.append((chunk_id, doc, meta))
        ids = [row[0] for row in kept]
        documents = [row[1] for row in kept]
        metadatas = [row[2] for row in kept]
    if added_ids:
        row = collection.get(ids=list(added_ids), include=["documents", "metadatas"])
        new_ids = list(row.get("ids") or [])
        new_docs = list(row.get("documents") or [])
        new_metas = list(row.get("metadatas") or [])
        if len(new_ids) != len(new_docs):
            return False
        plain_new = decrypt_documents_batch(new_docs)
        for chunk_id, doc, meta in zip(new_ids, plain_new, new_metas):
            meta_out = decrypt_metadata(dict(meta or {}))
            ids.append(chunk_id)
            documents.append(doc)
            metadatas.append(meta_out)
    if not documents:
        json_path.unlink(missing_ok=True)
        _bm25_paths(db_path)[1].unlink(missing_ok=True)
        log.warning("BM25 incremental: corpus empty after delta — index files removed.")
        return True
    tokenized = [tokenize_for_bm25(d) for d in documents]
    stored_docs, stored_metas = prepare_storage_batch(documents, metadatas)
    _write_json_corpus(
        db_path,
        ids=ids,
        documents=stored_docs,
        metadatas=stored_metas,
        tokenized=tokenized,
    )
    log.info(
        "BM25 incremental update — +%s -%s chunk(s), corpus size %s.",
        len(added_ids),
        len(deleted_ids),
        len(ids),
    )
    return True
