"""In-process cache for user scope snapshots (middleware grant resolution)."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Callable

from local_rag.security.org_roles import USER_ORG_ROLE_MEMBER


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
            return
        _cached_snapshots.pop(user_id, None)
        _cached_at.pop(user_id, None)


def load_user_scope_snapshot(
    user_id: str,
    *,
    loader: Callable[[str], UserScopeSnapshot | None] | None = None,
) -> UserScopeSnapshot | None:
    ttl = _ttl_seconds()
    now = time.monotonic()
    with _cache_lock:
        cached = _cached_snapshots.get(user_id)
        cached_time = _cached_at.get(user_id, 0.0)
        if cached is not None and (ttl <= 0 or (now - cached_time) < ttl):
            return cached

    def _default_loader(uid: str) -> UserScopeSnapshot | None:
        from local_rag.security.user_store import get_user_by_id, get_user_org_grants

        user = get_user_by_id(uid)
        if user is None:
            return None
        grants = get_user_org_grants(uid)
        org_roles = {
            grant.org_id: grant.role
            for grant in grants
        }
        if not org_roles and not user.is_platform_admin:
            org_roles = {}
        return _snapshot_from_user(user, org_roles)

    resolve = loader or _default_loader
    fresh = resolve(user_id)
    with _cache_lock:
        if fresh is not None:
            _cached_snapshots[user_id] = fresh
            _cached_at[user_id] = time.monotonic()
        else:
            _cached_snapshots.pop(user_id, None)
            _cached_at.pop(user_id, None)
    return fresh


def default_org_role_for_user(org_roles: dict[str, str], org_id: str) -> str:
    return org_roles.get(org_id, USER_ORG_ROLE_MEMBER)
