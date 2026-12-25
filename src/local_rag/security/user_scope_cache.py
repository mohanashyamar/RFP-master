"""In-process cache for user scope snapshots with optional Redis cross-worker invalidation."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from local_rag.logger import log
from local_rag.security.org_roles import USER_ORG_ROLE_MEMBER

_REDIS_GLOBAL_VER_KEY = "auth:scope_ver:__all__"
_REDIS_USER_VER_PREFIX = "auth:scope_ver:"


@dataclass(frozen=True)
class UserScopeSnapshot:
    is_active: bool
    is_platform_admin: bool
    org_roles: dict[str, str]
    token_version: int
    must_change_password: bool = False

    @property
    def org_grants(self) -> frozenset[str]:
        return frozenset(self.org_roles.keys())


_cache_lock = threading.Lock()
_cached_snapshots: dict[str, UserScopeSnapshot] = {}
_cached_at: dict[str, float] = {}
_cached_versions: dict[str, tuple[str, str]] = {}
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
            log.debug("[security] Redis client unavailable for user_scope_cache: %s", exc)
            return None
    return _redis_client


def _read_redis_versions(user_id: str) -> tuple[str, str] | None:
    client = _get_redis_client()
    if client is None:
        return None
    try:
        vals = client.mget([_REDIS_GLOBAL_VER_KEY, f"{_REDIS_USER_VER_PREFIX}{user_id}"])
        return (str(vals[0] or "0"), str(vals[1] or "0"))
    except Exception as exc:
        log.debug("[security] Redis version check failed for user_scope_cache: %s", exc)
        return None


def _bump_redis_version(user_id: str | None) -> None:
    client = _get_redis_client()
    if client is None:
        return
    key = _REDIS_GLOBAL_VER_KEY if user_id is None else f"{_REDIS_USER_VER_PREFIX}{user_id}"
    try:
        client.incr(key)
    except Exception as exc:
        log.debug("[security] Redis version bump failed for user_scope_cache: %s", exc)


def _ttl_seconds() -> float:
    raw = os.getenv("USER_SCOPE_CACHE_TTL_SECONDS", "30").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 30.0


def _snapshot_from_user(user: object, org_roles: dict[str, str]) -> UserScopeSnapshot:
    return UserScopeSnapshot(
        is_active=user.is_active,
        is_platform_admin=user.is_platform_admin,
        org_roles=dict(org_roles),
        token_version=user.token_version,
        must_change_password=bool(getattr(user, "must_change_password", False)),
    )


def invalidate_user_scope_cache(user_id: str | None = None) -> None:
    with _cache_lock:
        if user_id is None:
            _cached_snapshots.clear()
            _cached_at.clear()
            _cached_versions.clear()
        else:
            _cached_snapshots.pop(user_id, None)
            _cached_at.pop(user_id, None)
            _cached_versions.pop(user_id, None)
    _bump_redis_version(user_id)


def load_user_scope_snapshot(
    user_id: str,
    *,
    loader: Callable[[str], UserScopeSnapshot | None] | None = None,
) -> UserScopeSnapshot | None:
    ttl = _ttl_seconds()
    redis_ver = _read_redis_versions(user_id) if ttl > 0 else None
    now = time.monotonic()
    if ttl > 0:
        with _cache_lock:
            cached = _cached_snapshots.get(user_id)
            cached_time = _cached_at.get(user_id, 0.0)
            cached_ver = _cached_versions.get(user_id)
            version_ok = redis_ver is None or cached_ver == redis_ver
            if cached is not None and version_ok and (now - cached_time) < ttl:
                return cached

    def _default_loader(uid: str) -> UserScopeSnapshot | None:
        from local_rag.security.user_store import get_user_by_id, get_user_org_grants

        user = get_user_by_id(uid)
        if user is None:
            return None
        grants = get_user_org_grants(uid)
        org_roles = {grant.org_id: grant.role for grant in grants}
        if not org_roles and not user.is_platform_admin:
            org_roles = {}
        return _snapshot_from_user(user, org_roles)

    resolve = loader or _default_loader
    fresh = resolve(user_id)
    with _cache_lock:
        if ttl > 0 and fresh is not None:
            _cached_snapshots[user_id] = fresh
            _cached_at[user_id] = time.monotonic()
            if redis_ver is not None:
                _cached_versions[user_id] = redis_ver
        else:
            _cached_snapshots.pop(user_id, None)
            _cached_at.pop(user_id, None)
            _cached_versions.pop(user_id, None)
    return fresh


def default_org_role_for_user(org_roles: dict[str, str], org_id: str) -> str:
    return org_roles.get(org_id, USER_ORG_ROLE_MEMBER)
