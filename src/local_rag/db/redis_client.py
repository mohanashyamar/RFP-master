"""Shared Redis client singleton for the kernel (rate limiting, caching)."""

from __future__ import annotations

import os
from typing import Any

from local_rag.logger import log

_redis_client: Any = None
_async_redis_client: Any = None


def get_redis_client():
    """Return a module-level Redis client (lazy init from REDIS_URL)."""
    global _redis_client
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    if _redis_client is None:
        try:
            import redis

            _redis_client = redis.from_url(url, decode_responses=True)
            log.debug("[db] Redis client initialised url_prefix=%s", url[:30])
        except Exception as exc:
            log.warning("[db] Redis unavailable: %s", exc)
            return None
    return _redis_client


async def get_async_redis_client():
    """Return async Redis client for FastAPI middleware and async workers."""
    global _async_redis_client
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    if _async_redis_client is None:
        try:
            import redis.asyncio as aioredis

            _async_redis_client = aioredis.from_url(url, decode_responses=True)
            log.debug("[db] Async Redis client initialised url_prefix=%s", url[:30])
        except Exception as exc:
            log.warning("[db] Async Redis unavailable: %s", exc)
            return None
    return _async_redis_client

