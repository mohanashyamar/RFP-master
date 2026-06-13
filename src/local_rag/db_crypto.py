"""
core/db_crypto.py
-----------------
Optional AES-256-GCM encryption for document text at rest in Chroma and BM25.

Vectors are computed from plaintext at ingest time; only stored text fields are
encrypted. Legacy indexes without the enc:v1: prefix are read as plaintext.
"""

from __future__ import annotations

import base64
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from local_rag.logger import log

ENC_PREFIX = "enc:v1:"
_NONCE_BYTES = 12
_KEY_BYTES = 32
_cached_key: bytes | None = None
_key_load_attempted = False
_cached_key_source: str = ""


def _config_str(name: str, default: str = "") -> str:
    from local_rag import config

    return str(getattr(config, name, default) or default).strip()


class DbEncryptionError(RuntimeError):
    """Raised when encryption is misconfigured or ciphertext is invalid."""


def is_db_encryption_enabled() -> bool:
    return bool(_config_str("SMARTD_DB_ENCRYPTION_KEY"))


def reset_key_cache_for_tests() -> None:
    global _cached_key, _key_load_attempted, _cached_key_source
    _cached_key = None
    _key_load_attempted = False
    _cached_key_source = ""


def invalidate_key_cache_if_changed(raw_key: str) -> None:
    """Clear module cache when runtime config reloads a different encryption key."""
    global _cached_key, _key_load_attempted, _cached_key_source
    normalized = (raw_key or "").strip()
    if normalized == _cached_key_source:
        return
    _cached_key = None
    _key_load_attempted = False
    _cached_key_source = normalized


def validate_encryption_key_at_startup() -> None:
    """Fail fast when encryption is enabled but the key is missing or malformed."""
    if not is_db_encryption_enabled():
        return
    _load_key()


def _load_key() -> bytes | None:
    global _cached_key, _key_load_attempted, _cached_key_source
    if _key_load_attempted:
        return _cached_key
    _key_load_attempted = True
    raw = _config_str("SMARTD_DB_ENCRYPTION_KEY")
    _cached_key_source = raw
    if not raw:
        _cached_key = None
        return None
    try:
        key = base64.b64decode(raw, validate=True)
    except Exception as exc:
        log.critical("[security] DB encryption key invalid: %s", exc)
        raise DbEncryptionError(
            "SMARTD_DB_ENCRYPTION_KEY must be standard base64 encoding 32 raw bytes."
        ) from exc
    if len(key) != _KEY_BYTES:
        log.critical(
            "[security] DB encryption key invalid: decoded length %d expected %d",
            len(key),
            _KEY_BYTES,
        )
        raise DbEncryptionError(
            f"SMARTD_DB_ENCRYPTION_KEY must decode to {_KEY_BYTES} bytes (got {len(key)})."
        )
    _cached_key = key
    return _cached_key


def is_encrypted_payload(text: str) -> bool:
    return bool(text) and text.startswith(ENC_PREFIX)


def encrypt_text(plain: str) -> str:
    if not plain:
        return plain
    key = _load_key()
    if key is None:
        return plain
    nonce = os.urandom(_NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, plain.encode("utf-8"), None)
    blob = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{ENC_PREFIX}{blob}"


def decrypt_text(stored: str) -> str:
    if not stored or not is_encrypted_payload(stored):
        return stored
    key = _load_key()
    if key is None:
        log.error("[security] DB decryption failed: encryption key not configured")
        raise DbEncryptionError(
            "Encrypted chunks are present but SMARTD_DB_ENCRYPTION_KEY is not set."
        )
    payload = stored[len(ENC_PREFIX) :]
    try:
        raw = base64.urlsafe_b64decode(payload.encode("ascii"))
    except Exception as exc:
        log.error("[security] DB decryption failed: invalid payload encoding: %s", exc)
        raise DbEncryptionError("Invalid encrypted document payload.") from exc
    if len(raw) < _NONCE_BYTES + 1:
        raise DbEncryptionError("Encrypted document payload is too short.")
    nonce, ciphertext = raw[:_NONCE_BYTES], raw[_NONCE_BYTES:]
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, None).decode("utf-8")
    except Exception as exc:
        log.error("[security] DB decryption failed: %s", exc)
        raise DbEncryptionError("Failed to decrypt document (wrong key or corrupt data).") from exc


def encrypt_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    if not is_db_encryption_enabled():
        return meta
    out = dict(meta)
    rerank = (out.get("rerank_text") or "").strip()
    if rerank:
        out["rerank_text"] = encrypt_text(rerank)
    out["db_encrypted"] = "true"
    return out


def decrypt_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    if meta.get("db_encrypted") != "true" and not is_encrypted_payload(
        str(meta.get("rerank_text") or "")
    ):
        return meta
    out = dict(meta)
    rerank = out.get("rerank_text")
    if isinstance(rerank, str) and rerank:
        out["rerank_text"] = decrypt_text(rerank)
    return out


def prepare_storage_batch(
    documents: list[str],
    metadatas: list[dict[str, Any]],
) -> tuple[list[str], list[dict[str, Any]]]:
    if not is_db_encryption_enabled():
        return documents, metadatas
    stored_docs = [encrypt_text(d) for d in documents]
    stored_metas = [encrypt_metadata(m) for m in metadatas]
    return stored_docs, stored_metas


def decrypt_documents_batch(documents: list[str]) -> list[str]:
    return [decrypt_text(d) for d in documents]


def collection_add_batch(
    collection: Any,
    embedding_fn: Any,
    ids: list[str],
    documents: list[str],
    metadatas: list[dict[str, Any]],
    *,
    batch_size: int = 32,
) -> None:
    """Add chunks to Chroma; precompute embeddings when encryption is enabled."""
    for start in range(0, len(documents), batch_size):
        batch_docs = documents[start : start + batch_size]
        batch_metas = metadatas[start : start + batch_size]
        batch_ids = ids[start : start + batch_size]
        if is_db_encryption_enabled():
            embeddings = embedding_fn(batch_docs)
            stored_docs, stored_metas = prepare_storage_batch(batch_docs, batch_metas)
            collection.add(
                documents=stored_docs,
                embeddings=embeddings,
                metadatas=stored_metas,
                ids=batch_ids,
            )
        else:
            collection.add(
                documents=batch_docs,
                metadatas=batch_metas,
                ids=batch_ids,
            )
