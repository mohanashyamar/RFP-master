"""Organization-level ingest index quotas with concurrency-safe reservation."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from local_rag.ingest.limits_env import ingest_org_chunk_quota
from local_rag.logger import log

__all__ = [
    "assert_org_chunk_quota_headroom",
    "ingest_org_chunk_quota",
    "org_indexed_chunk_count",
    "reserve_org_chunk_quota",
]

_QUOTA_RESERVE_PREFIX = "ingest:quota:reserved:"
_QUOTA_RESERVE_TTL_SECONDS = 300
_LOCKS_GUARD = threading.Lock()
_ORG_LOCKS: dict[str, threading.Lock] = {}
_ORG_RESERVED: dict[str, int] = {}

_REDIS_RESERVE_LUA = """
local current_reserved = tonumber(redis.call("get", KEYS[1]) or "0")
local indexed = tonumber(ARGV[1])
local delta = tonumber(ARGV[2])
local quota = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])
if indexed + current_reserved + delta > quota then
    return -(indexed + current_reserved + delta)
end
local next_val = current_reserved + delta
redis.call("set", KEYS[1], tostring(next_val), "EX", ttl)
return next_val
"""

_REDIS_RELEASE_LUA = """
local current_reserved = tonumber(redis.call("get", KEYS[1]) or "0")
local delta = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
local next_val = current_reserved - delta
if next_val <= 0 then
    redis.call("del", KEYS[1])
    return 0
end
redis.call("set", KEYS[1], tostring(next_val), "EX", ttl)
return next_val
"""


def _org_lock(org_id: str) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _ORG_LOCKS.get(org_id)
        if lock is None:
            lock = threading.Lock()
            _ORG_LOCKS[org_id] = lock
        return lock


def _redis_client():
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    try:
        from local_rag.db.redis_client import get_redis_client

        client = get_redis_client()
        if client is not None:
            return client
    except Exception:
        pass
    return None


def _redis_reserve_key(org_id: str) -> str:
    return f"{_QUOTA_RESERVE_PREFIX}{org_id}"


def _current_reserved_chunks(org_id: str) -> int:
    local = _ORG_RESERVED.get(org_id, 0)
    client = _redis_client()
    if client is not None:
        try:
            raw = client.get(_redis_reserve_key(org_id))
            if raw is not None:
                return max(local, int(raw))
        except Exception:
            pass
    return local


def org_indexed_chunk_count(org_id: str) -> int:
    from local_rag.org.chunk_stats import org_chunk_stats

    stats = org_chunk_stats(org_id)
    return int(stats.get("chunk_count", 0) or 0)


def assert_org_chunk_quota_headroom(*, org_id: str | None, additional_chunks: int) -> None:
    quota = ingest_org_chunk_quota(org_id)
    if quota <= 0 or additional_chunks <= 0:
        return
    oid = (org_id or "").strip()
    if not oid:
        return
    with _org_lock(oid):
        current = org_indexed_chunk_count(oid)
        reserved = _current_reserved_chunks(oid)
        projected = current + reserved + additional_chunks
        if projected > quota:
            raise RuntimeError(
                f"Organization chunk quota exceeded ({projected}/{quota}). "
                "Delete indexed content or raise INGEST_ORG_CHUNK_QUOTA."
            )


@contextmanager
def reserve_org_chunk_quota(*, org_id: str | None, additional_chunks: int) -> Iterator[None]:
    """Atomically reserve chunk quota headroom across concurrent ingests for an org."""
    quota = ingest_org_chunk_quota(org_id)
    oid = (org_id or "").strip()
    if quota <= 0 or additional_chunks <= 0 or not oid:
        yield
        return

    lock = _org_lock(oid)
    redis_client = _redis_client()
    redis_reserved = False
    with lock:
        current = org_indexed_chunk_count(oid)
        if redis_client is not None and callable(getattr(redis_client, "eval", None)):
            try:
                res = int(
                    redis_client.eval(
                        _REDIS_RESERVE_LUA,
                        1,
                        _redis_reserve_key(oid),
                        str(current),
                        str(additional_chunks),
                        str(quota),
                        str(_QUOTA_RESERVE_TTL_SECONDS),
                    )
                )
                if res < 0:
                    raise RuntimeError(
                        f"Organization chunk quota exceeded ({-res}/{quota}). "
                        "Delete indexed content or raise INGEST_ORG_CHUNK_QUOTA."
                    )
                redis_reserved = True
            except RuntimeError:
                raise
            except Exception as exc:
                log.warning("Redis org quota reservation unavailable, using local lock: %s", exc)
        if not redis_reserved:
            local_reserved = _ORG_RESERVED.get(oid, 0)
            projected = current + local_reserved + additional_chunks
            if projected > quota:
                raise RuntimeError(
                    f"Organization chunk quota exceeded ({projected}/{quota}). "
                    "Delete indexed content or raise INGEST_ORG_CHUNK_QUOTA."
                )
        _ORG_RESERVED[oid] = _ORG_RESERVED.get(oid, 0) + additional_chunks

    stop_renew = threading.Event()
    renewer: threading.Thread | None = None
    if redis_reserved and redis_client is not None and callable(getattr(redis_client, "expire", None)):
        key = _redis_reserve_key(oid)
        interval = max(5, _QUOTA_RESERVE_TTL_SECONDS // 3)

        def _renew_quota_ttl() -> None:
            while not stop_renew.wait(interval):
                try:
                    redis_client.expire(key, _QUOTA_RESERVE_TTL_SECONDS)
                except Exception as exc:
                    log.warning("Failed to renew Redis org quota reservation TTL: %s", exc)

        renewer = threading.Thread(target=_renew_quota_ttl, name=f"quota-renew-{oid}", daemon=True)
        renewer.start()

    try:
        yield
    finally:
        stop_renew.set()
        if renewer is not None:
            renewer.join(timeout=2.0)
        with lock:
            remaining = _ORG_RESERVED.get(oid, 0) - additional_chunks
            if remaining <= 0:
                _ORG_RESERVED.pop(oid, None)
            else:
                _ORG_RESERVED[oid] = remaining
            if redis_reserved and redis_client is not None:
                try:
                    redis_client.eval(
                        _REDIS_RELEASE_LUA,
                        1,
                        _redis_reserve_key(oid),
                        str(additional_chunks),
                        str(_QUOTA_RESERVE_TTL_SECONDS),
                    )
                except Exception as exc:
                    log.warning("Failed to release Redis org quota reservation: %s", exc)
