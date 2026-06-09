"""Shared Redis client singleton for the kernel (rate limiting, caching)."""

from __future__ import annotations

import os
from typing import Any

_redis_client: Any = None


def get_redis_client():
    """Return a module-level Redis client (lazy init from REDIS_URL)."""
    global _redis_client
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    if _redis_client is None:
        import redis

        _redis_client = redis.from_url(url, decode_responses=True)
    return _redis_client
