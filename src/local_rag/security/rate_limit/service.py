"""Layered rate limiting: Redis -> Postgres (auth) -> memory -> fail-closed."""

from __future__ import annotations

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
    policy_for_kind,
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
        from api.middleware.redis_client import get_redis_client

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
) -> RateLimitResult:
    if not rate_limit_enabled_for_kind(kind):
        _set_active_backend(RateLimitBackendName.UNAVAILABLE.value)
        return RateLimitResult(
            limited=False,
            unavailable=False,
            backend=RateLimitBackendName.UNAVAILABLE,
        )
    policy = policy_for_kind(kind)
    window_minute = int(time.time() // 60)
    digest = hashlib.sha256(bucket_key.encode("utf-8")).hexdigest()[:24]
    storage_key = f"{kind.value}:{digest}"
    mode = rate_limit_backend_mode()
    redis_client = _redis_client()
    chain = _backend_chain(policy, mode)
    last_error: Exception | None = None
    for backend in chain:
        try:
            count = _try_increment(backend, storage_key, window_minute, redis_client)
            limit = _effective_limit(policy, backend)
            _set_active_backend(backend.value)
            return RateLimitResult(
                limited=count > limit,
                unavailable=False,
                backend=backend,
                count=count,
                limit=limit,
            )
        except Exception as exc:
            last_error = exc
            log.debug("[rate_limit] backend %s failed: %s", backend.value, exc)
            continue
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
        limit = _effective_limit(policy, RateLimitBackendName.MEMORY)
        _set_active_backend(RateLimitBackendName.MEMORY.value)
        return RateLimitResult(
            limited=count > limit,
            unavailable=False,
            backend=RateLimitBackendName.MEMORY,
            count=count,
            limit=limit,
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


def evaluate_login_rate_limit(*, client_ip: str, email: str) -> LoginRateLimitStatus:
    ip_result = check_rate_limit(
        kind=RateLimitPolicyKind.AUTH_LOGIN,
        bucket_key=f"ip:{client_ip or 'unknown'}",
    )
    if ip_result.unavailable:
        return LoginRateLimitStatus.UNAVAILABLE
    if ip_result.limited:
        return LoginRateLimitStatus.LIMITED
    email_result = check_rate_limit(
        kind=RateLimitPolicyKind.AUTH_LOGIN,
        bucket_key=f"email:{email.strip().lower()}",
    )
    if email_result.unavailable:
        return LoginRateLimitStatus.UNAVAILABLE
    if email_result.limited:
        return LoginRateLimitStatus.LIMITED
    return LoginRateLimitStatus.ALLOWED


def is_login_rate_limited(*, client_ip: str, email: str) -> bool:
    status = evaluate_login_rate_limit(client_ip=client_ip, email=email)
    return status != LoginRateLimitStatus.ALLOWED
