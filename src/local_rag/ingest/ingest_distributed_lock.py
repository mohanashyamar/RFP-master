"""Optional Redis distributed lock for multi-worker ingest."""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from collections.abc import Iterator

from local_rag.ingest.errors import IngestBusy
from local_rag.logger import log

_LOCK_PREFIX = "ingest:lock:"


def _distributed_lock_enabled() -> bool:
    if os.getenv("INGEST_REDIS_LOCK", "").strip().lower() not in {"1", "true", "yes"}:
        return False
    return bool(os.getenv("REDIS_URL", "").strip())


def _redis_client():
    import redis

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    return redis.from_url(url, decode_responses=True)


@contextmanager
def ingest_redis_lock(*, org_id: str | None, project_id: str | None, label: str) -> Iterator[None]:
    """Acquire a short-lived Redis lock when ``INGEST_REDIS_LOCK`` is enabled."""
    if not _distributed_lock_enabled():
        yield
        return
    scope = ":".join(part for part in (org_id, project_id or label) if part)
    key = f"{_LOCK_PREFIX}{scope}"
    token = uuid.uuid4().hex
    ttl = max(30, int(os.getenv("INGEST_REDIS_LOCK_TTL_SECONDS", "7200") or "7200"))
    client = _redis_client()
    acquired = bool(client.set(key, token, nx=True, ex=ttl))
    if not acquired:
        raise IngestBusy(
            f"Ingest is already running ({label!r}). "
            "Wait for the current ingest to finish.",
        )
    log.debug("ingest redis lock acquired key=%s", key)
    try:
        yield
    finally:
        try:
            current = client.get(key)
            if current == token:
                client.delete(key)
        except Exception as exc:
            log.warning("ingest redis lock release failed key=%s error=%s", key, exc)
