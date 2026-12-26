"""BM25 sparse index load, rebuild, and search."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

from local_rag import config
from local_rag.logger import log
from local_rag.db_crypto import (
    decrypt_documents_batch,
    decrypt_metadata,
    decrypt_text,
    encrypt_text,
    is_db_encryption_enabled,
    prepare_storage_batch,
)
from local_rag.index.parent_child import search_result_from_stored_hit
from local_rag.index.types import SearchResult, tokenize_for_bm25

_DEFAULT_DEV_KEY = "smartd-bm25-index-dev-key"

BM25_JSON_NAME = "bm25_corpus.json"
BM25_HMAC_NAME = "bm25_index.hmac"
# Legacy sidecar from older builds; ignored unless JSON is missing (re-ingest recommended).
BM25_PICKLE_NAME = "bm25_index.pkl"


def _bm25_paths(db_path: Path) -> tuple[Path, Path]:
    return (
        db_path / BM25_JSON_NAME,
        db_path / BM25_HMAC_NAME,
    )


def _hmac_key() -> bytes:
    import os
    bm25_raw = os.environ.get("SMARTD_BM25_HMAC_KEY", "").strip()
    if bm25_raw:
        return bm25_raw.encode("utf-8")
    enc_raw = (config.SMARTD_DB_ENCRYPTION_KEY or "").strip()
    if enc_raw:
        return hmac.new(
            b"smartd-bm25-hmac-v1",
            enc_raw.encode("utf-8"),
            hashlib.sha256,
        ).digest()
    from local_rag.runtime.dev_mode import is_dev_mode

    if not is_dev_mode():
        raise RuntimeError(
            "SMARTD_BM25_HMAC_KEY or SMARTD_DB_ENCRYPTION_KEY is required for BM25 index signing "
            "(or use SMARTD_DEPLOY_PROFILE=dev-docker for local development only)."
        )
    log.warning("BM25 HMAC key not set — using dev key, not safe for production")
    return _DEFAULT_DEV_KEY.encode("utf-8")


def _sign_bytes(data: bytes) -> str:
    return hmac.new(_hmac_key(), data, hashlib.sha256).hexdigest()


def _verify_signed_bytes(data: bytes, signature_path: Path) -> bool:
    if not signature_path.is_file():
        return False
    expected = signature_path.read_text(encoding="utf-8").strip()
    return _verify_signature(data, expected)


def _verify_signature(data: bytes, expected_signature: str) -> bool:
    return hmac.compare_digest(_sign_bytes(data), expected_signature.strip())


def _write_json_corpus(
    db_path: Path,
    *,
    ids: list[str],
    documents: list[str],
    metadatas: list[dict],
    tokenized: list[list[str]],
) -> None:
    if is_db_encryption_enabled():
        payload: dict[str, Any] = {
            "version": 3,
            "ids": ids,
            "documents": documents,
            "metadatas": metadatas,
            "tokenized": [],
            "tokenized_enc": encrypt_text(json.dumps(tokenized, ensure_ascii=False)),
        }
    else:
        payload = {
            "version": 2,
            "ids": ids,
            "documents": documents,
            "metadatas": metadatas,
            "tokenized": tokenized,
        }
    # Sign the payload before adding the hmac field so the signature covers a
    # deterministic serialisation (sort_keys guarantees stable key order).
    inner_text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    payload["hmac"] = _sign_bytes(inner_text.encode("utf-8"))
    final_text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    try:
        from local_rag.index.bm25_object_storage import write_bm25_sidecar_atomic

        write_bm25_sidecar_atomic(db_path, json_text=final_text)
    except (TypeError, OSError, ValueError) as exc:
        log.warning("BM25 JSON corpus not written: %s", exc)


def _verify_inline_hmac(raw_text: str) -> bool:
    """Verify a BM25 JSON file where the HMAC is embedded as a top-level field."""
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        return False
    stored_hmac = data.get("hmac")
    if not stored_hmac:
        return False
    # Reconstruct the payload as signed: all fields except "hmac", same sort_keys.
    inner = {k: v for k, v in data.items() if k != "hmac"}
    inner_text = json.dumps(inner, ensure_ascii=False, sort_keys=True)
    return hmac.compare_digest(_sign_bytes(inner_text.encode("utf-8")), stored_hmac)


def _load_from_json_corpus(json_path: Path, *, db_path: Path) -> dict | None:
    from local_rag.index.bm25_corpus_load import (
        parse_bm25_corpus_payload,
        read_verified_local_json,
        read_verified_sidecar,
    )
    from local_rag.index.bm25_object_storage import read_bm25_inline_json, read_bm25_sidecar

    # Fast path: inline-HMAC format (single-file, one atomic write, local or remote).
    if json_path.is_file():
        try:
            raw_text = json_path.read_text(encoding="utf-8")
            if _verify_inline_hmac(raw_text):
                return parse_bm25_corpus_payload(raw_text)
        except OSError:
            pass
    remote_inline = read_bm25_inline_json(db_path)
    if remote_inline is not None and _verify_inline_hmac(remote_inline):
        return parse_bm25_corpus_payload(remote_inline)

    # Fallback: two-file sidecar format (backward compat with older builds).
    _, hmac_path = _bm25_paths(db_path)
    raw_text = read_verified_sidecar(
        db_path,
        read_bm25_sidecar=read_bm25_sidecar,
        verify_signature=_verify_signature,
    )
    if raw_text is None:
        raw_text = read_verified_local_json(
            json_path,
            verify_signed_bytes=_verify_signed_bytes,
            hmac_path=hmac_path,
        )
    if raw_text is None:
        return None
    return parse_bm25_corpus_payload(raw_text)


def rebuild_bm25_from_collection(collection: Any, *, db_path: Path) -> None:
    """Rebuild BM25 from full Chroma collection (decrypt before tokenize)."""
    _rebuild_bm25_from_pages(_iter_collection_pages(collection), db_path=db_path)


def rebuild_bm25_from_dense_store(
    store: Any,
    *,
    db_path: Path,
    org_id: str | None = None,
) -> None:
    """Rebuild BM25 by scanning a ``DenseVectorStore`` implementation."""
    from local_rag.index.bm25_dense_export import iter_dense_store_chunks

    _rebuild_bm25_from_pages(
        iter_dense_store_chunks(store, org_id=org_id),
        db_path=db_path,
    )


def _iter_collection_pages(collection: Any, *, batch_size: int = 5000):
    offset = 0
    while True:
        batch = collection.get(
            include=["documents", "metadatas"],
            limit=batch_size,
            offset=offset,
        )
        batch_ids = list(batch.get("ids") or [])
        if not batch_ids:
            break
        yield (
            batch_ids,
            list(batch.get("documents") or []),
            list(batch.get("metadatas") or []),
        )
        if len(batch_ids) < batch_size:
            break
        offset += len(batch_ids)


def _rebuild_bm25_from_pages(pages, *, db_path: Path) -> None:
    target = db_path
    target.mkdir(parents=True, exist_ok=True)
    _json_path, _hmac_path = _bm25_paths(target)
    legacy_pkl = target / BM25_PICKLE_NAME

    ids: list[str] = []
    docs: list[str] = []
    metas: list[dict] = []
    for batch_ids, batch_docs, batch_metas in pages:
        ids.extend(batch_ids)
        docs.extend(batch_docs)
        metas.extend(batch_metas)

    if not docs:
        from local_rag.index.bm25_object_storage import delete_bm25_sidecar

        delete_bm25_sidecar(target)
        legacy_pkl.unlink(missing_ok=True)
        log.warning("BM25 rebuild: collection empty — index files removed.")
        return

    plain_docs = decrypt_documents_batch(list(docs))
    tokenized = [tokenize_for_bm25(d) for d in plain_docs]
    stored_docs, stored_metas = prepare_storage_batch(plain_docs, list(metas))
    if not is_db_encryption_enabled():
        stored_docs, stored_metas = plain_docs, list(metas)

    _write_json_corpus(
        target,
        ids=list(ids),
        documents=stored_docs,
        metadatas=stored_metas,
        tokenized=tokenized,
    )
    legacy_pkl.unlink(missing_ok=True)
    log.info("BM25 index written — %s documents.", len(docs))


def decode_stored_hit(doc: str, meta: dict) -> tuple[str, dict]:
    meta_out = decrypt_metadata(meta or {})
    return decrypt_text(doc), meta_out


def load_bm25_payload(db_path: Path) -> dict | None:
    json_path, _ = _bm25_paths(db_path)
    from_json = _load_from_json_corpus(json_path, db_path=db_path)
    if from_json is not None:
        if from_json.get("documents"):
            from_json["documents"] = decrypt_documents_batch(list(from_json["documents"]))
            from_json["metadatas"] = [
                decrypt_metadata(dict(m)) for m in from_json.get("metadatas", [])
            ]
        return from_json

    legacy_pkl = db_path / BM25_PICKLE_NAME
    if legacy_pkl.is_file():
        log.warning(
            "Legacy BM25 pickle index at %s — re-run ingest to rebuild signed JSON index.",
            legacy_pkl,
        )
    return None


def search_bm25_payload(
    payload: dict | None,
    query: str,
    n_results: int,
    where: dict | None = None,
) -> list[SearchResult]:
    if not payload or n_results <= 0:
        return []
    tokenized_query = tokenize_for_bm25(query)
    if not tokenized_query:
        return []
    bm25 = payload["index"]
    ids_list = payload.get("ids") or []
    metas = payload.get("metadatas") or []
    candidate_indexes = [
        index
        for index, meta in enumerate(metas)
        if _metadata_matches_where(meta, where)
    ]
    if not candidate_indexes:
        return []
    batch_scores = bm25.get_batch_scores(tokenized_query, candidate_indexes)
    scores = dict(zip(candidate_indexes, batch_scores, strict=True))
    top_n_idx = sorted(
        candidate_indexes,
        key=lambda i: scores[i],
        reverse=True,
    )[:n_results]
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


def _metadata_matches_where(
    meta: dict | None,
    where: dict | None,
    *,
    _depth: int = 0,
) -> bool:
    from local_rag.index.vector_validation import MAX_FILTER_DEPTH

    if _depth > MAX_FILTER_DEPTH:
        return False
    if where is None:
        return True
    if not isinstance(where, dict):
        return False
    metadata = meta or {}
    if "$and" in where and not _matches_boolean_clauses(
        metadata, where.get("$and"), require_all=True, depth=_depth + 1
    ):
        return False
    if "$or" in where and not _matches_boolean_clauses(
        metadata, where.get("$or"), require_all=False, depth=_depth + 1
    ):
        return False
    for key, predicate in where.items():
        if key in {"$and", "$or"}:
            continue
        if not _matches_field_predicate(metadata, key, predicate):
            return False
    return True


def _matches_boolean_clauses(
    metadata: dict[str, Any],
    clauses: Any,
    *,
    require_all: bool,
    depth: int = 1,
) -> bool:
    if not isinstance(clauses, list):
        return False
    if any(not isinstance(clause, dict) for clause in clauses):
        return False
    evaluator = all if require_all else any
    return evaluator(_metadata_matches_where(metadata, clause, _depth=depth) for clause in clauses)


_CONTAINS = "$contains"
_KNOWN_PREDICATE_OPS = frozenset({"$eq", "$in", _CONTAINS})


def _matches_contains(value: Any, needle: str) -> bool:
    needle_lower = needle.strip().lower()
    if not needle_lower:
        return True
    if isinstance(value, list):
        return needle_lower in {str(item or "").strip().lower() for item in value}
    haystack = "" if value is None else str(value)
    if "," in haystack:
        return needle_lower in {part.strip().lower() for part in haystack.split(",") if part.strip()}
    return haystack.strip().lower() == needle_lower


def _scalar_equal(key: str, value: Any, expected: Any) -> bool:
    if key == "type" and isinstance(value, str) and isinstance(expected, str):
        return value.strip().lower() == expected.strip().lower()
    return value == expected


def _matches_field_predicate(metadata: dict[str, Any], key: str, predicate: Any) -> bool:
    value = metadata.get(key)
    if not isinstance(predicate, dict):
        # Bare scalar equality (e.g. {"source": "doc.md"}) is equivalent to {"$eq": value}.
        if isinstance(predicate, (str, int, float, bool)):
            return _scalar_equal(key, value, predicate)
        return False
    if not predicate:
        return False
    if "$eq" in predicate and not _scalar_equal(key, value, predicate.get("$eq")):
        return False
    if "$in" in predicate:
        allowed = predicate.get("$in")
        if not isinstance(allowed, list) or value not in allowed:
            return False
    if _CONTAINS in predicate and not _matches_contains(value, str(predicate.get(_CONTAINS) or "")):
        return False
    return all(op in _KNOWN_PREDICATE_OPS for op in predicate)
