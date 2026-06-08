"""Redis-backed JWT ``jti`` denylist for immediate access-token revocation."""

from __future__ import annotations

import os
import time
from typing import Any

_redis_client: Any = None


def _redis_client():
    global _redis_client
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    if _redis_client is None:
        import redis

        _redis_client = redis.from_url(url, decode_responses=True)
    return _redis_client


def _deny_key(jti: str) -> str:
    return f"auth:deny:{jti}"


def deny_access_token_jti(jti: str, *, expires_at_unix: int) -> bool:
    """Block ``jti`` until the access token would have expired. Returns True if stored."""
    client = _redis_client()
    if client is None:
        return False
    ttl_seconds = max(1, int(expires_at_unix) - int(time.time()))
    try:
        client.setex(_deny_key(jti), ttl_seconds, "1")
        return True
    except Exception:
        return False


def is_access_token_jti_denied(jti: str) -> bool:
    client = _redis_client()
    if client is None:
        return False
    try:
        return bool(client.exists(_deny_key(jti)))
    except Exception:
        return False
