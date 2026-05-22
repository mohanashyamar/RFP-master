"""BM25 sparse index load, rebuild, and search."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import pickle
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi

from local_rag import config
from local_rag.db_crypto import (
    decrypt_documents_batch,
    decrypt_metadata,
    decrypt_text,
    is_db_encryption_enabled,
    prepare_storage_batch,
)
from local_rag.index.parent_child import search_result_from_stored_hit
from local_rag.index.types import SearchResult, tokenize_for_bm25

_log = logging.getLogger(__name__)

_DEFAULT_DEV_KEY = "rfp-bm25-index-dev-key"
_DEV_MODE_VALUES = frozenset({"1", "true", "yes"})

BM25_PICKLE_NAME = "bm25_index.pkl"
BM25_JSON_NAME = "bm25_corpus.json"
BM25_HMAC_NAME = "bm25_index.hmac"


def _bm25_paths(db_path: Path) -> tuple[Path, Path, Path]:
    return (
        db_path / BM25_PICKLE_NAME,
        db_path / BM25_JSON_NAME,
        db_path / BM25_HMAC_NAME,
    )


def _hmac_key() -> bytes:
    raw = (config.RFP_DB_ENCRYPTION_KEY or "").strip()
    if raw:
        return raw.encode("utf-8")
    dev_mode = os.environ.get("LOCAL_RAG_DEV_MODE", "").strip().lower() in _DEV_MODE_VALUES
    if dev_mode:
        _log.warning("BM25 index: using dev encryption key — DO NOT use in production")
        return _DEFAULT_DEV_KEY.encode("utf-8")
    raise RuntimeError(
        "RFP_DB_ENCRYPTION_KEY is not set. "
        "Set it to a 32-byte base64 key, or set LOCAL_RAG_DEV_MODE=1 for local dev."
    )


def _sign_pickle(data: bytes) -> str:
    return hmac.new(_hmac_key(), data, hashlib.sha256).hexdigest()


def _verify_pickle(data: bytes, signature_path: Path) -> bool:
    if not signature_path.is_file():
        return False
    expected = signature_path.read_text(encoding="utf-8").strip()
    return hmac.compare_digest(_sign_pickle(data), expected)


def _write_json_corpus(
    db_path: Path,
    *,
    ids: list[str],
    documents: list[str],
    metadatas: list[dict],
    tokenized: list[list[str]],
) -> None:
    _, json_path, _ = _bm25_paths(db_path)
    payload = {
        "version": 1,
        "ids": ids,
        "documents": documents,
        "metadatas": metadatas,
        "tokenized": tokenized,
    }
    try:
        json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except (TypeError, OSError) as exc:
        _log.warning("BM25 JSON corpus not written: %s", exc)


def _load_from_json_corpus(json_path: Path) -> dict | None:
    if not json_path.is_file():
        return None
    try:
        raw = json.loads(json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        _log.warning("BM25 JSON corpus unreadable: %s", exc)
        return None
    tokenized = raw.get("tokenized") or []
    if not tokenized:
        return None
    return {
        "index": BM25Okapi(tokenized),
        "documents": raw.get("documents") or [],
        "metadatas": raw.get("metadatas") or [],
        "ids": raw.get("ids") or [],
    }


def rebuild_bm25_from_collection(collection: Any, db_path: Path | None = None) -> None:
    """Rebuild BM25 from full Chroma collection (decrypt before tokenize)."""
    target = db_path or config.active_vector_db_path()
    target.mkdir(parents=True, exist_ok=True)
    pkl_path, json_path, hmac_path = _bm25_paths(target)

    all_data = collection.get(include=["documents", "metadatas"])
    docs = all_data.get("documents") or []
    metas = all_data.get("metadatas") or []
    ids = all_data.get("ids") or []

    if not docs:
        pkl_path.unlink(missing_ok=True)
        json_path.unlink(missing_ok=True)
        hmac_path.unlink(missing_ok=True)
        _log.warning("BM25 rebuild: collection empty — index files removed.")
        return

    plain_docs = decrypt_documents_batch(list(docs))
    tokenized = [tokenize_for_bm25(d) for d in plain_docs]
    stored_docs, stored_metas = prepare_storage_batch(plain_docs, list(metas))
    if not is_db_encryption_enabled():
        stored_docs, stored_metas = plain_docs, list(metas)

    bm25_payload = {
        "index": BM25Okapi(tokenized),
        "documents": stored_docs,
        "metadatas": stored_metas,
        "ids": ids,
    }
    blob = pickle.dumps(bm25_payload)
    pkl_path.write_bytes(blob)
    signature = _sign_pickle(blob)
    hmac_path.write_text(signature, encoding="utf-8")
    if is_db_encryption_enabled():
        json_path.unlink(missing_ok=True)
    else:
        _write_json_corpus(
            target,
            ids=list(ids),
            documents=stored_docs,
            metadatas=stored_metas,
            tokenized=tokenized,
        )
    _log.info("BM25 index written — %s documents.", len(docs))


def decode_stored_hit(doc: str, meta: dict) -> tuple[str, dict]:
    meta_out = decrypt_metadata(meta or {})
    return decrypt_text(doc), meta_out


def load_bm25_payload(db_path: Path) -> dict | None:
    _, json_path, _ = _bm25_paths(db_path)
    from_json = _load_from_json_corpus(json_path)
    if from_json is not None:
        if from_json.get("documents"):
            from_json["documents"] = decrypt_documents_batch(list(from_json["documents"]))
            from_json["metadatas"] = [
                decrypt_metadata(dict(m)) for m in from_json.get("metadatas", [])
            ]
        return from_json

    pkl_path, _, hmac_path = _bm25_paths(db_path)
    if not pkl_path.is_file():
        return None
    blob = pkl_path.read_bytes()
    if not _verify_pickle(blob, hmac_path):
        _log.warning("BM25 pickle HMAC mismatch — ignoring bm25_index.pkl")
        return _load_from_json_corpus(json_path)
    payload = pickle.loads(blob)
    if payload and payload.get("documents"):
        payload["documents"] = decrypt_documents_batch(list(payload["documents"]))
        payload["metadatas"] = [
            decrypt_metadata(dict(m))
            for m in payload.get("metadatas", [])
        ]
    return payload


def search_bm25_payload(
    payload: dict | None,
    query: str,
    n_results: int,
) -> list[SearchResult]:
    if not payload:
        return []
    tokenized_query = tokenize_for_bm25(query)
    bm25 = payload["index"]
    ids_list = payload.get("ids") or []
    scores = bm25.get_scores(tokenized_query)
    top_n_idx = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:n_results]
    results: list[SearchResult] = []
    for idx in top_n_idx:
        if scores[idx] <= 0:
            continue
        doc = payload["documents"][idx]
        meta = payload["metadatas"][idx]
        doc, meta = decode_stored_hit(doc, meta)
        chunk_id = ids_list[idx] if idx < len(ids_list) else ""
        results.append(search_result_from_stored_hit(
            doc,
            meta,
            chunk_id=chunk_id,
            vector_score=round(float(scores[idx]), 4),
        ))
    return results
