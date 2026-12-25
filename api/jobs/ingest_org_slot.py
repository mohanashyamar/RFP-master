"""Atomic Redis reservation for per-org ingest concurrency."""

from __future__ import annotations

_RESERVE_SLOT_LUA = """
if redis.call('SISMEMBER', KEYS[1], ARGV[1]) == 1 then
  return 1
end
if redis.call('SCARD', KEYS[1]) >= tonumber(ARGV[2]) then
  return 0
end
redis.call('SADD', KEYS[1], ARGV[1])
return 1
"""


def reserve_redis_org_slot(client: object, key: str, namespace: str, max_concurrent: int) -> bool:
    """Add ``namespace`` to the org set only when the set is below ``max_concurrent``."""
    reserved = client.eval(_RESERVE_SLOT_LUA, 1, key, namespace, int(max_concurrent))
    return int(reserved or 0) == 1


def release_local_org_slot(active_by_org: dict, lock, oid: str, ns: str) -> None:
    with lock:
        active = active_by_org.get(oid, set())
        active.discard(ns)
        if not active:
            active_by_org.pop(oid, None)
