"""Encrypted credential store for RAG Builder (API keys by reference id)."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

from local_rag import config
from local_rag.db_crypto import decrypt_text, encrypt_text, is_encrypted_payload
from local_rag.security.paths import write_text_under_root
from local_rag.workspace.schema import WORKSPACE_DIR_NAME

CREDENTIALS_FILENAME = "credentials.json"
DEFAULT_SCOPE = "default"
_WORKSPACE_ROOT = config.PROJECT_ROOT / "projects" / WORKSPACE_DIR_NAME


def _credentials_path() -> Path:
    _WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    return _WORKSPACE_ROOT / CREDENTIALS_FILENAME


def _encryption_required() -> bool:
    """Credentials must be encrypted when a key is configured."""
    key = (os.getenv("SMARTD_CREDENTIAL_KEY") or "").strip()
    if key:
        return True
    return bool((getattr(config, "RFP_DB_ENCRYPTION_KEY", "") or "").strip())


def _load_store() -> dict[str, Any]:
    path = _credentials_path()
    if not path.is_file():
        return {"scopes": {DEFAULT_SCOPE: {"credentials": []}}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data.get("scopes"), dict):
        return data
    legacy = list(data.get("credentials") or [])
    return {"scopes": {DEFAULT_SCOPE: {"credentials": legacy}}}


def _save_store(data: dict[str, Any]) -> None:
    _WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    write_text_under_root(
        _WORKSPACE_ROOT,
        CREDENTIALS_FILENAME,
        json.dumps(data, indent=2),
    )


def _scope_bucket(store: dict[str, Any], scope: str) -> list[dict[str, Any]]:
    scopes = store.setdefault("scopes", {})
    bucket = scopes.setdefault(scope, {"credentials": []})
    creds = bucket.get("credentials")
    if not isinstance(creds, list):
        creds = []
        bucket["credentials"] = creds
    return creds


def _encrypt_api_key(plain: str) -> tuple[str, bool]:
    if not plain:
        return plain, False
    if not _encryption_required():
        return plain, False
    encrypted = encrypt_text(plain)
    return encrypted, is_encrypted_payload(encrypted)


def _decrypt_api_key(stored: str) -> str:
    if not stored:
        return stored
    if is_encrypted_payload(stored):
        return decrypt_text(stored)
    return stored


def _public_entry(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": raw.get("id"),
        "label": raw.get("label"),
        "provider": raw.get("provider"),
        "base_url": raw.get("base_url"),
        "scope": raw.get("scope", DEFAULT_SCOPE),
    }


def list_credentials(*, scope: str = DEFAULT_SCOPE) -> list[dict[str, Any]]:
    """Return credential metadata without secrets."""
    store = _load_store()
    items: list[dict[str, Any]] = []
    for raw in _scope_bucket(store, scope):
        if isinstance(raw, dict):
            items.append(_public_entry(raw))
    return items


def get_credential_secret(
    credential_id: str,
    *,
    scope: str = DEFAULT_SCOPE,
) -> dict[str, Any] | None:
    store = _load_store()
    for raw in _scope_bucket(store, scope):
        if not isinstance(raw, dict) or raw.get("id") != credential_id:
            continue
        out = dict(raw)
        api_key = str(out.get("api_key", "") or "")
        out["api_key"] = _decrypt_api_key(api_key)
        return out
    return None


def upsert_credential(
    *,
    label: str,
    provider: str,
    api_key: str,
    base_url: str | None = None,
    credential_id: str | None = None,
    scope: str = DEFAULT_SCOPE,
) -> dict[str, Any]:
    store = _load_store()
    creds = _scope_bucket(store, scope)
    cid = credential_id or f"cred-{uuid.uuid4().hex[:12]}"
    enc_key, encrypted_flag = _encrypt_api_key(api_key)
    entry: dict[str, Any] = {
        "id": cid,
        "label": label.strip(),
        "provider": provider.strip().lower(),
        "api_key": enc_key,
        "base_url": (base_url or "").strip() or None,
        "scope": scope,
        "api_key_encrypted": encrypted_flag,
    }
    replaced = False
    for i, raw in enumerate(creds):
        if isinstance(raw, dict) and raw.get("id") == cid:
            creds[i] = entry
            replaced = True
            break
    if not replaced:
        creds.append(entry)
    _save_store(store)
    return _public_entry(entry)


def delete_credential(credential_id: str, *, scope: str = DEFAULT_SCOPE) -> bool:
    """Remove a credential by id. Returns True when an entry was deleted."""
    store = _load_store()
    creds = _scope_bucket(store, scope)
    remaining = [raw for raw in creds if not (isinstance(raw, dict) and raw.get("id") == credential_id)]
    if len(remaining) == len(creds):
        return False
    store["scopes"][scope]["credentials"] = remaining
    _save_store(store)
    return True
