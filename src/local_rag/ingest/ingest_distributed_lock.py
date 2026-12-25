"""Redis distributed lock for multi-worker ingest with atomic Lua renew/release."""

from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from local_rag.ingest.errors import IngestBusy
from local_rag.logger import log

_LOCK_PREFIX = "ingest:lock:"
_DEFAULT_LOCK_TTL_SECONDS = 120
_DISABLED_VALUES = frozenset({"0", "false", "no", "off"})

_RENEW_LUA = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("expire", KEYS[1], tonumber(ARGV[2]))
else
    return 0
end
"""

_RELEASE_LUA = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


def _distributed_lock_enabled() -> bool:
    if not os.getenv("REDIS_URL", "").strip():
        return False
    raw = os.getenv("INGEST_REDIS_LOCK", "").strip().lower()
    if raw in _DISABLED_VALUES:
        return False
    return True


def _redis_client():
    from local_rag.db.redis_client import get_redis_client

    client = get_redis_client(default_url="redis://localhost:6379/0")
    if client is None:
        import redis

        url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
        return redis.from_url(url, decode_responses=True)
    return client


def _atomic_renew(client, key: str, token: str, ttl: int) -> bool:
    eval_fn = getattr(client, "eval", None)
    if callable(eval_fn):
        return bool(eval_fn(_RENEW_LUA, 1, key, token, str(ttl)))
    if client.get(key) != token:
        return False
    return bool(client.expire(key, ttl))


def _atomic_release(client, key: str, token: str) -> bool:
    eval_fn = getattr(client, "eval", None)
    if callable(eval_fn):
        return bool(eval_fn(_RELEASE_LUA, 1, key, token))
    if client.get(key) == token:
        return bool(client.delete(key))
    return False


@contextmanager
def ingest_redis_lock(*, org_id: str | None, project_id: str | None, label: str) -> Iterator[None]:
    """Acquire a short-lived Redis lock with heartbeat renewal when REDIS_URL is configured."""
    if not _distributed_lock_enabled():
        yield
        return
    scope = ":".join(part for part in (org_id, project_id or label) if part)
    key = f"{_LOCK_PREFIX}{scope}"
    token = uuid.uuid4().hex
    raw_ttl = os.getenv("INGEST_REDIS_LOCK_TTL_SECONDS", str(_DEFAULT_LOCK_TTL_SECONDS)).strip()
    if not raw_ttl:
        raw_ttl = str(_DEFAULT_LOCK_TTL_SECONDS)
    try:
        ttl = max(30, int(raw_ttl))
    except ValueError as exc:
        raise ValueError("INGEST_REDIS_LOCK_TTL_SECONDS must be an integer.") from exc
    import redis

    client = _redis_client()
    acquired = bool(client.set(key, token, nx=True, ex=ttl))
    if not acquired:
        raise IngestBusy(
            f"Ingest is already running ({label!r}). "
            "Wait for the current ingest to finish.",
        )
    log.debug("ingest redis lock acquired key=%s ttl=%s", key, ttl)
    stop = threading.Event()

    def _renew() -> None:
        interval = max(5, ttl // 3)
        while not stop.wait(interval):
            try:
                if not _atomic_renew(client, key, token, ttl):
                    log.warning("ingest redis lock lost key=%s", key)
                    return
            except (redis.RedisError, OSError) as exc:
                log.warning("ingest redis lock renew failed key=%s error=%s", key, exc)

    renewer = threading.Thread(target=_renew, name="ingest-lock-renew", daemon=True)
    renewer.start()
    try:
        yield
    finally:
        stop.set()
        renewer.join(timeout=1)
        try:
            _atomic_release(client, key, token)
        except (redis.RedisError, OSError) as exc:
            log.warning("ingest redis lock release failed key=%s error=%s", key, exc)
