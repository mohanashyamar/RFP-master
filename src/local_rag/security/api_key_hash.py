"""Hash API key secrets for storage (never persist plaintext)."""

from __future__ import annotations

import hashlib


def hash_api_key_secret(secret: str) -> str:
    normalized = (secret or "").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
