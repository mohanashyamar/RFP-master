"""Priority-tier ingest queue keys (high before standard)."""

from __future__ import annotations

import os

from local_rag.runtime.tenant_namespace import org_ingest_queue_key

INGEST_PRIORITY_HIGH = "high"
INGEST_PRIORITY_STANDARD = "standard"
_VALID = frozenset({INGEST_PRIORITY_HIGH, INGEST_PRIORITY_STANDARD})


def normalize_ingest_priority(raw: str | None) -> str:
    value = (raw or INGEST_PRIORITY_STANDARD).strip().lower()
    if value not in _VALID:
        return INGEST_PRIORITY_STANDARD
    return value


def ingest_queue_key_for_priority(*, org_id: str | None, priority: str) -> str:
    base = org_ingest_queue_key(org_id) if (org_id or "").strip() else "ingest:queue"
    if normalize_ingest_priority(priority) == INGEST_PRIORITY_HIGH:
        return f"{base}:high"
    return base


def resolve_worker_queue_keys(client, *, tenant_org: str | None = None) -> list[str]:
    """Return queue keys with high-priority lists polled before standard."""
    from api.jobs.ingest_queue import INGEST_QUEUES_SET_KEY, INGEST_QUEUE_KEY, _redis_client

    _ = _redis_client
    if tenant_org:
        high = ingest_queue_key_for_priority(org_id=tenant_org, priority=INGEST_PRIORITY_HIGH)
        standard = ingest_queue_key_for_priority(org_id=tenant_org, priority=INGEST_PRIORITY_STANDARD)
        client.sadd(INGEST_QUEUES_SET_KEY, high)
        client.sadd(INGEST_QUEUES_SET_KEY, standard)
        return [high, standard]
    keys = sorted(client.smembers(INGEST_QUEUES_SET_KEY) or [])
    if not keys:
        high = ingest_queue_key_for_priority(org_id=None, priority=INGEST_PRIORITY_HIGH)
        standard = INGEST_QUEUE_KEY
        client.sadd(INGEST_QUEUES_SET_KEY, high)
        client.sadd(INGEST_QUEUES_SET_KEY, standard)
        return [high, standard]
    high_keys = sorted(k for k in keys if k.endswith(":high"))
    standard_keys = sorted(k for k in keys if not k.endswith(":high"))
    ordered = high_keys + standard_keys
    return ordered if ordered else [INGEST_QUEUE_KEY]
