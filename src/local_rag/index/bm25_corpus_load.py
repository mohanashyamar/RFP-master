"""BM25 JSON corpus read and verify helpers."""

from __future__ import annotations

import json
from pathlib import Path

from rank_bm25 import BM25Okapi

from local_rag.logger import log


def parse_bm25_corpus_payload(raw_text: str) -> dict | None:
    try:
        raw = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        log.warning("BM25 JSON corpus unreadable: %s", exc)
        return None
    tokenized = raw.get("tokenized") or []
    if not tokenized and raw.get("tokenized_enc"):
        try:
            from local_rag.db_crypto import decrypt_text

            decrypted = decrypt_text(str(raw["tokenized_enc"]))
            parsed = json.loads(decrypted)
            if isinstance(parsed, list):
                tokenized = parsed
        except Exception as exc:
            log.warning("BM25 encrypted tokenized corpus unreadable: %s", exc)
            return None
    if not tokenized:
        return None
    return {
        "index": BM25Okapi(tokenized),
        "documents": raw.get("documents") or [],
        "metadatas": raw.get("metadatas") or [],
        "ids": raw.get("ids") or [],
    }


def read_verified_local_json(
    json_path: Path,
    *,
    verify_signed_bytes,
    hmac_path: Path,
) -> str | None:
    if not json_path.is_file():
        return None
    try:
        raw_text = json_path.read_text(encoding="utf-8")
        if not verify_signed_bytes(raw_text.encode("utf-8"), hmac_path):
            log.warning("BM25 JSON HMAC mismatch — ignoring %s", json_path.name)
            return None
    except OSError as exc:
        log.warning("BM25 JSON corpus unreadable: %s", exc)
        return None
    return raw_text


def read_verified_sidecar(
    db_path: Path,
    *,
    read_bm25_sidecar,
    verify_signature,
) -> str | None:
    sidecar = read_bm25_sidecar(db_path)
    if sidecar is None:
        return None
    raw_text, signature = sidecar
    if not verify_signature(raw_text.encode("utf-8"), signature):
        log.warning("BM25 JSON HMAC mismatch — ignoring sidecar at %s", db_path)
        return None
    return raw_text
