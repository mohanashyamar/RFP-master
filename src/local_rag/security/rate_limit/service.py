"""Layered rate limiting: Redis -> Postgres (auth) -> memory -> fail-closed."""

from __future__ import annotations

import asyncio
import hashlib
import os
import threading
import time
from dataclasses import dataclass
from enum import Enum

from local_rag.logger import log
from local_rag.security.rate_limit.memory_backend import MemoryRateLimitBackend
from local_rag.security.rate_limit.policy import (
    RateLimitPolicy,
    RateLimitPolicyKind,
    memory_limit_multiplier,
    rate_limit_backend_mode,
    rate_limit_enabled_for_kind,
)
from local_rag.security.rate_limit.postgres_backend import PostgresRateLimitBackend
from local_rag.security.rate_limit.redis_backend import RedisRateLimitBackend

_ACTIVE_BACKEND = "unavailable"
_BACKEND_LOCK = threading.Lock()
_MEMORY = MemoryRateLimitBackend()
_POSTGRES = PostgresRateLimitBackend()
_REDIS_WARNED = False


class RateLimitBackendName(str, Enum):
    REDIS = "redis"
    POSTGRES = "postgres"
    MEMORY = "memory"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class RateLimitResult:
    limited: bool
    unavailable: bool
    backend: RateLimitBackendName
    count: int = 0
    limit: int = 0


def active_rate_limit_backend() -> str:
    return _ACTIVE_BACKEND


def _set_active_backend(name: str) -> None:
    global _ACTIVE_BACKEND
    with _BACKEND_LOCK:
        if _ACTIVE_BACKEND != name:
            log.warning("[rate_limit] active backend switched to %s", name)
            _ACTIVE_BACKEND = name


def _redis_client():
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    try:
        from local_rag.db.redis_client import get_redis_client

        client = get_redis_client()
        if client is None:
            return None
        RedisRateLimitBackend(client).ping()
        return client
    except Exception as exc:
        global _REDIS_WARNED
        if not _REDIS_WARNED:
            log.warning("[rate_limit] Redis unavailable: %s", exc)
            _REDIS_WARNED = True
        return None


def _effective_limit(policy: RateLimitPolicy, backend: RateLimitBackendName) -> int:
    if backend == RateLimitBackendName.MEMORY:
        return max(1, int(policy.limit_per_minute * memory_limit_multiplier()))
    return policy.limit_per_minute


def _try_increment(
    backend: RateLimitBackendName,
    bucket_key: str,
    window_minute: int,
    redis_client: object | None,
) -> int:
    if backend == RateLimitBackendName.REDIS:
        if redis_client is None:
            raise RuntimeError("Redis client unavailable")
        return RedisRateLimitBackend(redis_client).increment(bucket_key, window_minute)
    if backend == RateLimitBackendName.POSTGRES:
        return _POSTGRES.increment(bucket_key, window_minute)
    return _MEMORY.increment(bucket_key, window_minute)


def _backend_chain(policy: RateLimitPolicy, mode: str) -> list[RateLimitBackendName]:
    if mode == "redis_only":
        return [RateLimitBackendName.REDIS]
    if policy.kind == RateLimitPolicyKind.AUTH_LOGIN:
        return [
            RateLimitBackendName.REDIS,
            RateLimitBackendName.POSTGRES,
        ]
    return [RateLimitBackendName.REDIS, RateLimitBackendName.MEMORY]


def check_rate_limit(
    *,
    kind: RateLimitPolicyKind,
    bucket_key: str,
    org_id: str | None = None,
) -> RateLimitResult:
    return _evaluate_rate_limit(
        kind=kind,
        bucket_key=bucket_key,
        org_id=org_id,
        redis_client=_redis_client(),
    )


async def check_rate_limit_async(
    *,
    kind: RateLimitPolicyKind,
    bucket_key: str,
    org_id: str | None = None,
) -> RateLimitResult:
    from local_rag.db.redis_client import get_async_redis_client

    async_client = await get_async_redis_client()
    return await _evaluate_rate_limit_async(
        kind=kind,
        bucket_key=bucket_key,
        org_id=org_id,
        async_redis_client=async_client,
    )


def _rate_limit_context(
    *,
    kind: RateLimitPolicyKind,
    bucket_key: str,
    org_id: str | None = None,
) -> tuple[RateLimitPolicy, str, str, list[RateLimitBackendName], object | None] | None:
    if not rate_limit_enabled_for_kind(kind):
        _set_active_backend(RateLimitBackendName.UNAVAILABLE.value)
        return None
    from local_rag.db.org_rate_limit_resolve import resolve_rate_limit_policy

    policy = resolve_rate_limit_policy(kind, org_id=org_id)
    window_minute = int(time.time() // 60)
    digest = hashlib.sha256(bucket_key.encode("utf-8")).hexdigest()[:24]
    storage_key = f"{kind.value}:{digest}"
    mode = rate_limit_backend_mode()
    chain = _backend_chain(policy, mode)
    return policy, storage_key, str(window_minute), chain, None


def _finalize_rate_limit_result(
    *,
    policy: RateLimitPolicy,
    backend: RateLimitBackendName,
    count: int,
) -> RateLimitResult:
    limit = _effective_limit(policy, backend)
    _set_active_backend(backend.value)
    return RateLimitResult(
        limited=count > limit,
        unavailable=False,
        backend=backend,
        count=count,
        limit=limit,
    )


def _evaluate_rate_limit(
    *,
    kind: RateLimitPolicyKind,
    bucket_key: str,
    org_id: str | None = None,
    redis_client: object | None,
) -> RateLimitResult:
    ctx = _rate_limit_context(kind=kind, bucket_key=bucket_key, org_id=org_id)
    if ctx is None:
        return RateLimitResult(
            limited=False,
            unavailable=False,
            backend=RateLimitBackendName.UNAVAILABLE,
        )
    policy, storage_key, window_minute, chain, _ = ctx
    window = int(window_minute)
    last_error: Exception | None = None
    for backend in chain:
        try:
            count = _try_increment(backend, storage_key, window, redis_client)
            return _finalize_rate_limit_result(policy=policy, backend=backend, count=count)
        except Exception as exc:
            last_error = exc
            log.debug("[rate_limit] backend %s failed: %s", backend.value, exc)
            continue
    return _failover_rate_limit(policy=policy, storage_key=storage_key, window_minute=window, last_error=last_error)


async def _evaluate_rate_limit_async(
    *,
    kind: RateLimitPolicyKind,
    bucket_key: str,
    org_id: str | None = None,
    async_redis_client: object | None,
) -> RateLimitResult:
    ctx = _rate_limit_context(kind=kind, bucket_key=bucket_key, org_id=org_id)
    if ctx is None:
        return RateLimitResult(
            limited=False,
            unavailable=False,
            backend=RateLimitBackendName.UNAVAILABLE,
        )
    policy, storage_key, window_minute, chain, _ = ctx
    window = int(window_minute)
    last_error: Exception | None = None
    for backend in chain:
        try:
            if backend == RateLimitBackendName.REDIS:
                if async_redis_client is None:
                    raise RuntimeError("Async Redis client unavailable")
                count = await RedisRateLimitBackend(async_redis_client).increment_async(
                    storage_key,
                    window,
                )
            elif backend == RateLimitBackendName.POSTGRES:
                count = await asyncio.to_thread(_POSTGRES.increment, storage_key, window)
            else:
                count = await asyncio.to_thread(_MEMORY.increment, storage_key, window)
            return _finalize_rate_limit_result(policy=policy, backend=backend, count=count)
        except Exception as exc:
            last_error = exc
            log.debug("[rate_limit] async backend %s failed: %s", backend.value, exc)
            continue
    return await asyncio.to_thread(
        _failover_rate_limit,
        policy=policy,
        storage_key=storage_key,
        window_minute=window,
        last_error=last_error,
    )


def _failover_rate_limit(
    *,
    policy: RateLimitPolicy,
    storage_key: str,
    window_minute: int,
    last_error: Exception | None,
) -> RateLimitResult:
    if policy.fail_closed:
        _set_active_backend(RateLimitBackendName.UNAVAILABLE.value)
        if last_error is not None:
            log.error("[rate_limit] all backends failed for auth login: %s", last_error)
        return RateLimitResult(
            limited=False,
            unavailable=True,
            backend=RateLimitBackendName.UNAVAILABLE,
        )
    try:
        count = _MEMORY.increment(storage_key, window_minute)
        return _finalize_rate_limit_result(
            policy=policy,
            backend=RateLimitBackendName.MEMORY,
            count=count,
        )
    except Exception as exc:
        log.error("[rate_limit] memory backend failed: %s", exc)
        _set_active_backend(RateLimitBackendName.UNAVAILABLE.value)
        return RateLimitResult(
            limited=False,
            unavailable=True,
            backend=RateLimitBackendName.UNAVAILABLE,
        )


class LoginRateLimitStatus(str, Enum):
    ALLOWED = "allowed"
    LIMITED = "limited"
    UNAVAILABLE = "unavailable"


def evaluate_login_rate_limit(
    *,
    client_ip: str,
    email: str,
    org_id: str | None = None,
) -> LoginRateLimitStatus:
    ip_result = check_rate_limit(
        kind=RateLimitPolicyKind.AUTH_LOGIN,
        bucket_key=f"ip:{client_ip or 'unknown'}",
        org_id=org_id,
    )
    if ip_result.unavailable:
        return LoginRateLimitStatus.UNAVAILABLE
    if ip_result.limited:
        log.warning("[rate_limit] Login rate limit hit bucket=ip:%s", client_ip or "unknown")
        return LoginRateLimitStatus.LIMITED
    email_result = check_rate_limit(
        kind=RateLimitPolicyKind.AUTH_LOGIN,
        bucket_key=f"email:{email.strip().lower()}",
        org_id=org_id,
    )
    if email_result.unavailable:
        return LoginRateLimitStatus.UNAVAILABLE
    if email_result.limited:
        log.warning("[rate_limit] Login rate limit hit bucket=email:%.3s***", email.strip().lower())
        return LoginRateLimitStatus.LIMITED
    return LoginRateLimitStatus.ALLOWED


def is_login_rate_limited(*, client_ip: str, email: str) -> bool:
    status = evaluate_login_rate_limit(client_ip=client_ip, email=email)
    return status != LoginRateLimitStatus.ALLOWED
