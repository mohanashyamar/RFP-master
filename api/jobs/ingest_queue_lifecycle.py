"""Ingest job heartbeat and stale running-job reconciliation."""

from __future__ import annotations

import json
import os
import time

from local_rag.logger import log

INGEST_HEARTBEAT_PREFIX = "ingest:heartbeat:"
_HEARTBEAT_STALE_SECONDS = 90.0


def _redis_client():
    from local_rag.db.redis_client import get_redis_client

    client = get_redis_client(default_url="redis://localhost:6379/0")
    if client is None:
        import redis

        url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
        return redis.from_url(url, decode_responses=True)
    return client


def _redis_available() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


def _heartbeat_key(job_id: str) -> str:
    return f"{INGEST_HEARTBEAT_PREFIX}{job_id}"


def ingest_job_timeout_seconds() -> float:
    raw = os.getenv("INGEST_JOB_TIMEOUT_SECONDS", "7200").strip()
    try:
        return max(60.0, float(raw))
    except ValueError:
        return 7200.0


def touch_ingest_heartbeat(job_id: str, *, ttl_seconds: int = 30) -> None:
    if not _redis_available():
        return
    try:
        client = _redis_client()
        client.set(_heartbeat_key(job_id), "1", ex=max(10, ttl_seconds))
    except Exception:
        pass


def clear_ingest_heartbeat(job_id: str) -> None:
    if not _redis_available():
        return
    try:
        client = _redis_client()
        client.delete(_heartbeat_key(job_id))
    except Exception:
        pass


def _job_has_fresh_heartbeat(job_id: str) -> bool:
    if not _redis_available():
        return False
    try:
        client = _redis_client()
        return bool(client.exists(_heartbeat_key(job_id)))
    except Exception:
        return False


def _running_job_matches_tenant(data: dict[str, object], tenant_org: str | None) -> bool:
    if not tenant_org:
        return True
    record_org = str(data.get("org_id") or "").strip()
    return not record_org or record_org == tenant_org


def _parse_running_job_entry(
    raw: str,
    *,
    tenant_org: str | None,
    now: float,
    stale_after: float,
) -> tuple[str, float] | None:
    data = json.loads(raw)
    if data.get("status") != "running":
        return None
    if not _running_job_matches_tenant(data, tenant_org):
        return None
    started_at = data.get("started_at")
    if started_at is None:
        return None
    age = now - float(started_at)
    job_id = str(data.get("job_id") or "")
    if age < stale_after or not job_id:
        return None
    return job_id, age


def _iter_stale_running_jobs(
    client,
    *,
    tenant_org: str | None,
    now: float,
    stale_after: float,
):
    for raw_key in client.scan_iter(match="ingest:job:*", count=100):
        raw = client.get(raw_key)
        if not raw:
            continue
        parsed = _parse_running_job_entry(
            raw,
            tenant_org=tenant_org,
            now=now,
            stale_after=stale_after,
        )
        if parsed is not None:
            yield parsed


def _reconcile_stale_job_record(job_id: str, age: float, now: float) -> bool:
    from api.jobs.ingest_queue import finalize_ingest_reservation, ingest_job_repository

    if _job_has_fresh_heartbeat(job_id):
        return False
    record = ingest_job_repository.get(job_id)
    if record is None or record.status != "running":
        return False
    record.status = "error"
    record.last_error = "Job marked stale after worker crash or timeout"
    record.finished_at = now
    record.logs.append("ERROR: Job marked stale after worker crash or timeout")
    ingest_job_repository.update(record)
    clear_ingest_heartbeat(job_id)
    finalize_ingest_reservation(record.namespace, org_id=record.org_id)
    log.warning(
        "Reconciled stale running ingest job job_id=%s ns=%s org=%s age_s=%.0f",
        job_id,
        record.namespace,
        record.org_id,
        age,
    )
    return True


def reconcile_stale_running_jobs(*, tenant_org: str | None = None) -> int:
    """Mark orphaned ``running`` jobs as error when heartbeat is stale."""
    if not _redis_available():
        return 0

    timeout = ingest_job_timeout_seconds()
    stale_after = min(_HEARTBEAT_STALE_SECONDS, max(timeout, 60.0))
    now = time.time()
    reconciled = 0
    try:
        client = _redis_client()
        for job_id, age in _iter_stale_running_jobs(
            client,
            tenant_org=tenant_org,
            now=now,
            stale_after=stale_after,
        ):
            if _reconcile_stale_job_record(job_id, age, now):
                reconciled += 1
    except Exception as exc:
        log.warning("Stale ingest job reconciliation failed: %s", exc, exc_info=True)
    if reconciled:
        log.info("Reconciled %d stale running ingest job(s)", reconciled)
    return reconciled
