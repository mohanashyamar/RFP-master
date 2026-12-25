"""Ingest dead-letter queue (DLQ), retry requeueing, and queue depth metrics."""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any

from api.jobs.ingest_queue_models import (
    INGEST_DLQ_KEY,
    INGEST_QUEUE_KEY,
    INGEST_QUEUES_SET_KEY,
    IngestJobRecord,
    _DEFAULT_MAX_ATTEMPTS,
    _queue_key_for_payload,
    _resolve_queue_key,
    org_ingest_dlq_key,
)
from local_rag.logger import log

_MEMORY_DLQ: dict[str, list[dict[str, Any]]] = {}
_MEMORY_DLQ_LOCK = threading.Lock()


def ingest_max_attempts() -> int:
    raw = os.getenv("INGEST_JOB_MAX_ATTEMPTS", str(_DEFAULT_MAX_ATTEMPTS)).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return _DEFAULT_MAX_ATTEMPTS


def _dlq_entry(record: IngestJobRecord, *, error: str) -> str:
    return json.dumps({
        "job_id": record.job_id,
        "namespace": record.namespace,
        "org_id": record.org_id,
        "project_id": record.project_id,
        "attempts": record.attempts,
        "error": error,
        "moved_at": time.time(),
    })


def move_job_to_dlq(record: IngestJobRecord, *, error: str) -> None:
    import api.jobs.ingest_queue as _iq

    record.status = "error"
    record.last_error = error
    record.finished_at = time.time()
    _iq.ingest_job_repository.update(record)
    _iq.finalize_ingest_reservation(record.namespace, org_id=record.org_id)
    client = _iq._redis_client()
    dlq_key = org_ingest_dlq_key(record.org_id)
    client.lpush(dlq_key, _dlq_entry(record, error=error))
    from local_rag.telemetry.metrics import record_ingest_dlq_depth

    record_ingest_dlq_depth(org_id=record.org_id or "", depth=int(client.llen(dlq_key)))
    log.error(
        "ingest job moved to DLQ job_id=%s attempts=%s error=%s",
        record.job_id,
        record.attempts,
        error,
    )


def requeue_job_record(record: IngestJobRecord, *, queue_key: str = INGEST_QUEUE_KEY) -> None:
    import api.jobs.ingest_queue as _iq

    record.status = "queued"
    _iq.ingest_job_repository.update(record)
    client = _iq._redis_client()
    client.sadd(INGEST_QUEUES_SET_KEY, queue_key)
    client.lpush(
        queue_key,
        json.dumps({"job_id": record.job_id, "namespace": record.namespace}),
    )


def handle_ingest_job_failure(
    record: IngestJobRecord,
    *,
    error: str,
    queue_key: str | None = None,
) -> None:
    record.attempts += 1
    record.last_error = error
    if record.attempts >= ingest_max_attempts():
        move_job_to_dlq(record, error=error)
        return
    log.warning(
        "Ingest job failed — requeueing ns=%s job_id=%s attempt=%d/%d error=%s",
        record.namespace,
        record.job_id,
        record.attempts,
        ingest_max_attempts(),
        error,
    )
    resolved_queue = queue_key or _queue_key_for_payload(record.payload)
    requeue_job_record(record, queue_key=resolved_queue)


def record_memory_dlq_entry(
    *,
    org_id: str | None,
    job_id: str,
    namespace: str,
    project_id: str | None,
    error: str,
    attempts: int = 1,
) -> None:
    oid = (org_id or "").strip() or "_global"
    entry = {
        "job_id": job_id,
        "namespace": namespace,
        "org_id": org_id,
        "project_id": project_id,
        "attempts": attempts,
        "error": error,
        "moved_at": time.time(),
    }
    with _MEMORY_DLQ_LOCK:
        bucket = _MEMORY_DLQ.setdefault(oid, [])
        bucket.insert(0, entry)
        del bucket[200:]


def ingest_queue_depth(*, org_id: str | None = None) -> int:
    import api.jobs.ingest_queue as _iq

    if not _iq._redis_available():
        with _iq._MEMORY_NAMESPACE_LOCK:
            if org_id:
                oid = org_id.strip()
                return sum(
                    1
                    for key, rec in _iq._MEMORY_NAMESPACE_JOBS.items()
                    if key.startswith(f"{oid}:") and rec.status == "queued"
                )
            return sum(1 for rec in _iq._MEMORY_NAMESPACE_JOBS.values() if rec.status == "queued")
    try:
        client = _iq._redis_client()
        queue_key = _resolve_queue_key(org_id)
        return int(client.llen(queue_key) or 0)
    except Exception:
        return 0


def ingest_webhook_retry_depth(*, org_id: str | None = None) -> int:
    import api.jobs.ingest_queue as _iq

    if not _iq._redis_available():
        from api.jobs.ingest_webhooks import memory_webhook_retry_depth

        return memory_webhook_retry_depth(org_id=org_id)
    try:
        client = _iq._redis_client()
        if not org_id:
            return int(client.llen("ingest:webhook:retry") or 0)
        oid = org_id.strip()
        raw_items = client.lrange("ingest:webhook:retry", 0, -1) or []
        count = 0
        for raw in raw_items:
            try:
                parsed = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                continue
            if str(parsed.get("org_id") or "").strip() == oid:
                count += 1
        return count
    except Exception:
        return 0


def _parse_dlq_entries(raw_items: list[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for raw in raw_items:
        try:
            entries.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return entries


def _list_memory_dlq_entries(org_id: str | None, capped: int) -> list[dict[str, Any]]:
    with _MEMORY_DLQ_LOCK:
        if org_id:
            return list(_MEMORY_DLQ.get(org_id.strip(), []))[:capped]
        entries: list[dict[str, Any]] = []
        for items in _MEMORY_DLQ.values():
            entries.extend(items)
        entries.sort(key=lambda item: float(item.get("moved_at") or 0), reverse=True)
        return entries[:capped]


def _list_redis_dlq_for_org(client, org_id: str, capped: int) -> list[dict[str, Any]]:
    return _parse_dlq_entries(client.lrange(org_ingest_dlq_key(org_id), 0, max(0, capped - 1)))


def _list_all_redis_dlq_entries(client, limit: int) -> list[dict[str, Any]]:
    end = max(0, limit - 1)
    entries = _parse_dlq_entries(client.lrange(INGEST_DLQ_KEY, 0, end))
    for key in sorted(client.scan_iter(match="ingest:dlq:*", count=50)):
        if key == INGEST_DLQ_KEY:
            continue
        entries.extend(_parse_dlq_entries(client.lrange(key, 0, end)))
        if len(entries) >= limit:
            break
    return entries[:limit]


def list_dlq_entries(*, org_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    import api.jobs.ingest_queue as _iq

    capped = max(1, min(limit, 200))
    if not _iq._redis_available():
        return _list_memory_dlq_entries(org_id, capped)
    client = _iq._redis_client()
    if org_id:
        return _list_redis_dlq_for_org(client, org_id, capped)
    return _list_all_redis_dlq_entries(client, capped)


def requeue_dlq_job(job_id: str, *, org_id: str | None = None) -> bool:
    import api.jobs.ingest_queue as _iq

    if not _iq._redis_available():
        return False
    client = _iq._redis_client()
    dlq_keys = [org_ingest_dlq_key(org_id)] if org_id else [INGEST_DLQ_KEY]
    if not org_id:
        dlq_keys.extend(
            sorted(k for k in client.scan_iter(match="ingest:dlq:*", count=50) if k != INGEST_DLQ_KEY)
        )
    expected_org = (org_id or "").strip()
    for dlq_key in dlq_keys:
        items = client.lrange(dlq_key, 0, -1)
        for raw in items:
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                log.warning("DLQ entry has invalid JSON — skipping raw_len=%d", len(raw))
                continue
            if str(entry.get("job_id")) != job_id:
                continue
            record = _iq.ingest_job_repository.get(job_id)
            if record is None:
                client.lrem(dlq_key, 1, raw)
                log.error("DLQ requeue failed: job record not found job_id=%s", job_id)
                return False
            record_org = (record.org_id or "").strip()
            if expected_org and record_org and record_org != expected_org:
                log.warning(
                    "[security] Blocked cross-org DLQ requeue job_id=%s expected_org=%s record_org=%s",
                    job_id,
                    expected_org,
                    record_org,
                )
                return False
            client.lrem(dlq_key, 1, raw)
            record.attempts = 0
            record.last_error = None
            record.status = "queued"
            record.finished_at = None
            target_queue = (
                _queue_key_for_payload(record.payload)
                if record.payload
                else _resolve_queue_key(record.org_id)
            )
            requeue_job_record(record, queue_key=target_queue)
            log.info("DLQ job requeued job_id=%s ns=%s org=%s", job_id, record.namespace, record.org_id)
            return True
    return False
