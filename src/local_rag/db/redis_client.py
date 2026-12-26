"""Shared Redis client singleton pool for the kernel and workers."""

from __future__ import annotations

import os
import threading
from typing import Any

from local_rag.logger import log

_LOCK = threading.Lock()
_redis_clients: dict[str, Any] = {}
_async_redis_clients: dict[str, Any] = {}


def get_redis_client(*, default_url: str = ""):
    """Return a pooled Redis client cached by URL (lazy init from REDIS_URL)."""
    url = os.getenv("REDIS_URL", "").strip() or default_url.strip()
    if not url:
        return None
    cached = _redis_clients.get(url)
    if cached is not None:
        return cached
    with _LOCK:
        cached = _redis_clients.get(url)
        if cached is not None:
            return cached
        try:
            import redis

            client = redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=5,
                health_check_interval=30,
            )
            _redis_clients[url] = client
            log.debug("[db] Redis client initialised url_prefix=%s", url[:30])
            return client
        except Exception as exc:
            log.warning("[db] Redis unavailable: %s", exc)
            return None


def get_async_redis_client():
    """Return async Redis client cached by URL for FastAPI middleware and async workers."""
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    cached = _async_redis_clients.get(url)
    if cached is not None:
        return cached
    with _LOCK:
        cached = _async_redis_clients.get(url)
        if cached is not None:
            return cached
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(url, decode_responses=True)
            _async_redis_clients[url] = client
            log.debug("[db] Async Redis client initialised url_prefix=%s", url[:30])
            return client
        except Exception as exc:
            log.warning("[db] Async Redis unavailable: %s", exc)
            return None
