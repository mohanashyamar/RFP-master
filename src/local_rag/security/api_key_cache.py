"""In-process cache for Postgres-backed API key registry."""

from __future__ import annotations

import threading
import time
from typing import Any

_cache_lock = threading.Lock()
_cached_registry: dict[str, frozenset[str]] | None = None
_cached_at: float = 0.0


def _ttl_seconds() -> float:
    import os

    raw = os.getenv("API_KEY_CACHE_TTL_SECONDS", "30").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 30.0


def invalidate_api_key_cache() -> None:
    global _cached_registry, _cached_at
    with _cache_lock:
        _cached_registry = None
        _cached_at = 0.0


def load_cached_postgres_api_keys(loader: Any) -> dict[str, frozenset[str]]:
    """Return cached registry or reload via ``loader`` (callable, no args)."""
    global _cached_registry, _cached_at
    ttl = _ttl_seconds()
    now = time.monotonic()
    with _cache_lock:
        if _cached_registry is not None and (ttl <= 0 or (now - _cached_at) < ttl):
            return dict(_cached_registry)
    fresh = loader()
    with _cache_lock:
        _cached_registry = dict(fresh)
        _cached_at = time.monotonic()
        return dict(_cached_registry)
