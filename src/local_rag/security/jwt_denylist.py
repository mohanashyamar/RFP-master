"""Redis-backed JWT ``jti`` denylist for immediate access-token revocation.

When ``REDIS_URL`` is set, a denylist lookup that cannot reach Redis denies the
token. Accepting the token would let a logged-out session continue until expiry.
When ``REDIS_URL`` is unset, revocation is not configured and the check is a no-op.
"""

from __future__ import annotations

import os
import time
from typing import Any

from local_rag.logger import log

_cached_redis_client: Any = None


def _get_redis_client() -> Any:
    global _cached_redis_client
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    if _cached_redis_client is None:
        import redis

        _cached_redis_client = redis.from_url(url, decode_responses=True)
    return _cached_redis_client


def _deny_key(jti: str) -> str:
    return f"auth:deny:{jti}"


def deny_access_token_jti(jti: str, *, expires_at_unix: int) -> bool:
    """Block ``jti`` until the access token would have expired. Returns True if stored."""
    client = _get_redis_client()
    if client is None:
        log.warning("[security] JTI revocation skipped — Redis unavailable jti=%s", jti)
        return False
    ttl_seconds = max(1, int(expires_at_unix) - int(time.time()))
    try:
        client.setex(_deny_key(jti), ttl_seconds, "1")
        return True
    except Exception as exc:
        log.error("[security] JTI revocation failed — token may remain valid jti=%s error=%s", jti, exc)
        return False


def is_access_token_jti_denied(jti: str) -> bool:
    url = os.getenv("REDIS_URL", "").strip()
    client = _get_redis_client()
    if client is None:
        if url:
            log.warning(
                "[security] JTI denylist unavailable — denying token (fail-closed) jti=%s",
                jti,
            )
            return True
        return False
    try:
        return bool(client.exists(_deny_key(jti)))
    except Exception as exc:
        log.warning(
            "[security] JTI denylist check failed — denying token (fail-closed) jti=%s error=%s",
            jti,
            exc,
        )
        return bool(url)


def check_production_revocation_readiness() -> bool:
    """Verify Redis-backed JWT revocation readiness.

    Raises RuntimeError when SMARTD_REQUIRE_REDIS_REVOCATION=1 and REDIS_URL is unset.
    Returns True if REDIS_URL is configured, False otherwise.
    """
    url = os.getenv("REDIS_URL", "").strip()
    if url:
        return True
    require_redis = os.getenv("SMARTD_REQUIRE_REDIS_REVOCATION", "").strip().lower() in {"1", "true", "yes"}
    if require_redis:
        raise RuntimeError(
            "REDIS_URL is required when SMARTD_REQUIRE_REDIS_REVOCATION=1 so logged-out access tokens are revoked immediately."
        )
    log.warning(
        "[security] REDIS_URL is not set; access-token JTI revocation on logout is disabled until token expiry."
    )
    return False
