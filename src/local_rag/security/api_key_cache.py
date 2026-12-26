"""In-process cache for Postgres-backed API key registry with optional Redis invalidation."""

from __future__ import annotations

import os
import threading
import time
from typing import Any

from local_rag.logger import log

_REDIS_API_KEY_VER_KEY = "auth:api_key_cache_ver"

_cache_lock = threading.Lock()
_cached_registry: dict[str, frozenset[str]] | None = None
_cached_role_maps: dict[str, dict[str, str]] | None = None
_cached_at: float = 0.0
_cached_version: str | None = None
_redis_client: Any = None


def _get_redis_client() -> Any:
    global _redis_client
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    if _redis_client is None:
        try:
            import redis

            _redis_client = redis.from_url(url, decode_responses=True)
        except Exception as exc:
            log.debug("[security] Redis client unavailable for api_key_cache: %s", exc)
            return None
    return _redis_client


def _read_redis_version() -> str | None:
    client = _get_redis_client()
    if client is None:
        return None
    try:
        val = client.get(_REDIS_API_KEY_VER_KEY)
        return str(val or "0")
    except Exception as exc:
        log.debug("[security] Redis version check failed for api_key_cache: %s", exc)
        return None


def _bump_redis_version() -> None:
    client = _get_redis_client()
    if client is None:
        return
    try:
        client.incr(_REDIS_API_KEY_VER_KEY)
    except Exception as exc:
        log.debug("[security] Redis version bump failed for api_key_cache: %s", exc)


def _ttl_seconds() -> float:
    raw = os.getenv("API_KEY_CACHE_TTL_SECONDS", "30").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 30.0


def invalidate_api_key_cache() -> None:
    global _cached_registry, _cached_role_maps, _cached_at, _cached_version
    with _cache_lock:
        _cached_registry = None
        _cached_role_maps = None
        _cached_at = 0.0
        _cached_version = None
    _bump_redis_version()


def _clone_role_maps(role_maps: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    return {k: dict(v) for k, v in role_maps.items()}


def load_cached_postgres_api_key_registries(
    loader: Any,
) -> tuple[dict[str, frozenset[str]], dict[str, dict[str, str]]]:
    """Return cached (registry, role_maps) atomically or reload via loader."""
    global _cached_registry, _cached_role_maps, _cached_at, _cached_version
    ttl = _ttl_seconds()
    redis_ver = _read_redis_version() if ttl > 0 else None
    now = time.monotonic()
    if ttl > 0:
        with _cache_lock:
            version_ok = redis_ver is None or _cached_version == redis_ver
            if (
                _cached_registry is not None
                and _cached_role_maps is not None
                and version_ok
                and (now - _cached_at) < ttl
            ):
                return dict(_cached_registry), _clone_role_maps(_cached_role_maps)
    fresh_registry, fresh_roles = loader()
    with _cache_lock:
        if ttl > 0:
            _cached_registry = dict(fresh_registry)
            _cached_role_maps = _clone_role_maps(fresh_roles)
            _cached_at = time.monotonic()
            _cached_version = redis_ver
        else:
            _cached_registry = None
            _cached_role_maps = None
            _cached_at = 0.0
            _cached_version = None
        return dict(fresh_registry), _clone_role_maps(fresh_roles)


def load_cached_postgres_api_keys(loader: Any) -> dict[str, frozenset[str]]:
    """Backward-compatible wrapper returning only the cached registry."""
    registry, _ = load_cached_postgres_api_key_registries(lambda: (loader(), {}))
    return registry
