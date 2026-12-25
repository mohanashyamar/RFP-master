"""Per-connector sync lock: Redis distributed lock with in-process fallback."""

from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from local_rag.logger import log

_LOCK_PREFIX = "connector:sync:lock:"
_DEFAULT_TTL_SECONDS = 900

_RELEASE_LUA = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""

_local_guard = threading.Lock()
_local_locks: dict[str, threading.Lock] = {}


class ConnectorSyncBusy(RuntimeError):
    """Raised when another sync for the same connector is already running."""


def _lock_key(org_id: str, project_id: str, connector_id: str) -> str:
    return f"{_LOCK_PREFIX}{org_id}:{project_id}:{connector_id}"


def _ttl_seconds() -> int:
    raw = os.getenv("CONNECTOR_SYNC_LOCK_TTL_SECONDS", str(_DEFAULT_TTL_SECONDS)).strip()
    try:
        return max(60, int(raw))
    except ValueError:
        return _DEFAULT_TTL_SECONDS


def _local_lock_for(key: str) -> threading.Lock:
    with _local_guard:
        lock = _local_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _local_locks[key] = lock
        return lock


@contextmanager
def _in_process_lock(key: str) -> Iterator[None]:
    lock = _local_lock_for(key)
    if not lock.acquire(blocking=False):
        raise ConnectorSyncBusy("A sync is already running for this connector.")
    try:
        yield
    finally:
        lock.release()


@contextmanager
def connector_sync_lock(*, org_id: str, project_id: str, connector_id: str) -> Iterator[None]:
    """Serialize sync/cleanup for one connector across workers (Redis) or threads (fallback)."""
    key = _lock_key(org_id, project_id, connector_id)
    redis_url = os.getenv("REDIS_URL", "").strip()
    with _in_process_lock(key):
        if not redis_url:
            yield
            return
        import redis

        token = uuid.uuid4().hex
        client = None
        acquired = False
        try:
            client = redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=3)
            acquired = bool(client.set(key, token, nx=True, ex=_ttl_seconds()))
        except (redis.RedisError, OSError) as exc:
            # Redis configured but unreachable: the in-process lock still serializes this
            # worker; log loudly so operators notice cross-worker protection is degraded.
            log.warning("connector sync redis lock unavailable key=%s error=%s", key, exc)
            yield
            return
        if not acquired:
            raise ConnectorSyncBusy("A sync is already running for this connector.")
        try:
            yield
        finally:
            try:
                client.eval(_RELEASE_LUA, 1, key, token)
            except (redis.RedisError, OSError) as exc:
                log.warning("connector sync redis lock release failed key=%s error=%s", key, exc)
