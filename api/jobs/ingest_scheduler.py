"""Deferred ingest execution via Redis sorted set."""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone

from local_rag.logger import log

INGEST_SCHEDULE_KEY = "ingest:schedule"


def _redis_client():
    import redis

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    return redis.from_url(url, decode_responses=True)


def _redis_available() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


def parse_run_after_utc(raw: str | None) -> float | None:
    value = (raw or "").strip()
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def schedule_ingest_job(*, job_id: str, run_at: float) -> None:
    if not _redis_available():
        raise RuntimeError("Redis is required for deferred ingest scheduling.")
    client = _redis_client()
    client.zadd(INGEST_SCHEDULE_KEY, {job_id: float(run_at)})


def promote_due_scheduled_jobs(*, tenant_org: str | None = None) -> int:
    """Move due scheduled jobs onto their priority ingest queues."""
    if not _redis_available():
        return 0
    from api.jobs.ingest_priority import ingest_queue_key_for_priority, normalize_ingest_priority
    from api.jobs.ingest_queue import ingest_job_repository

    client = _redis_client()
    now = time.time()
    due = client.zrangebyscore(INGEST_SCHEDULE_KEY, "-inf", now, start=0, num=50)
    promoted = 0
    for job_id in due:
        record = ingest_job_repository.get(job_id)
        if record is None:
            client.zrem(INGEST_SCHEDULE_KEY, job_id)
            continue
        if tenant_org and record.org_id and record.org_id != tenant_org:
            continue
        if record.status != "scheduled":
            client.zrem(INGEST_SCHEDULE_KEY, job_id)
            continue
        payload = record.payload or {}
        priority = normalize_ingest_priority(str(payload.get("priority") or ""))
        queue_key = ingest_queue_key_for_priority(org_id=record.org_id, priority=priority)
        record.status = "queued"
        ingest_job_repository.update(record)
        client.lpush(
            queue_key,
            __import__("json").dumps({"job_id": job_id, "namespace": record.namespace}),
        )
        client.zrem(INGEST_SCHEDULE_KEY, job_id)
        promoted += 1
        log.info(
            "Promoted scheduled ingest job job_id=%s ns=%s org=%s queue=%s",
            job_id,
            record.namespace,
            record.org_id,
            queue_key,
        )
    return promoted
