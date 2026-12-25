"""Incremental BM25 sidecar updates after partial Chroma ingest."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from local_rag.db_crypto import decrypt_documents_batch, decrypt_metadata, prepare_storage_batch
from local_rag.index.bm25_object_storage import read_bm25_sidecar
from local_rag.index.bm25_store import (
    _write_json_corpus,
    _bm25_paths,
    load_bm25_payload,
)
from local_rag.index.types import tokenize_for_bm25
from local_rag.logger import log


@contextmanager
def _bm25_sidecar_write_lock(db_path: Path) -> Iterator[None]:
    json_path, _ = _bm25_paths(db_path)
    lock_path = json_path.with_suffix(json_path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+b")
    try:
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        if sys.platform == "win32":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        else:
            import fcntl
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


def _load_bm25_corpus_rows(db_path: Path) -> tuple[list[str], list[str], list[dict]] | None:
    payload = load_bm25_payload(db_path)
    if payload is None:
        return None
    ids = list(payload.get("ids") or [])
    documents = list(payload.get("documents") or [])
    metadatas = list(payload.get("metadatas") or [])
    if len(ids) != len(documents) or len(ids) != len(metadatas):
        return None
    return ids, documents, metadatas


def _apply_bm25_deletions(
    ids: list[str],
    documents: list[str],
    metadatas: list[dict],
    deleted_ids: list[str],
) -> tuple[list[str], list[str], list[dict]]:
    deleted_set = set(deleted_ids)
    if not deleted_set:
        return ids, documents, metadatas
    kept: list[tuple[str, str, dict]] = []
    for chunk_id, doc, meta in zip(ids, documents, metadatas):
        if chunk_id not in deleted_set:
            kept.append((chunk_id, doc, meta))
    return [row[0] for row in kept], [row[1] for row in kept], [row[2] for row in kept]


def _append_bm25_additions(
    collection: Any,
    ids: list[str],
    documents: list[str],
    metadatas: list[dict],
    added_ids: list[str],
) -> bool:
    if not added_ids:
        return True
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
    return True


def _clear_empty_bm25_sidecar(db_path: Path) -> None:
    from local_rag.index.bm25_object_storage import delete_bm25_sidecar

    delete_bm25_sidecar(db_path)
    log.warning("BM25 incremental: corpus empty after delta — index files removed.")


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
    if not json_path.is_file() and read_bm25_sidecar(db_path) is None:
        return False
    with _bm25_sidecar_write_lock(db_path):
        loaded = _load_bm25_corpus_rows(db_path)
        if loaded is None:
            return False
        ids, documents, metadatas = loaded
        if not ids and not added_ids:
            return False
        ids, documents, metadatas = _apply_bm25_deletions(ids, documents, metadatas, list(deleted_ids) + list(added_ids))
        if not _append_bm25_additions(collection, ids, documents, metadatas, added_ids):
            return False
        if not documents:
            _clear_empty_bm25_sidecar(db_path)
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
