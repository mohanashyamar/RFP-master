"""Durable ingest job storage, concurrency, cancellation, and queue dispatch."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from typing import Any, Literal

from api.jobs.ingest_queue_models import (
    INGEST_CANCEL_PREFIX,
    INGEST_DLQ_KEY,
    INGEST_IDEMPOTENCY_PREFIX,
    INGEST_ORG_ACTIVE_PREFIX,
    INGEST_QUEUE_KEY,
    INGEST_QUEUES_SET_KEY,
    INGEST_RESERVE_PREFIX,
    IdempotencyScopeError,
    IngestJobRecord,
    IngestJobStatus,
    _DEFAULT_MAX_ATTEMPTS,
    _cancel_key,
    _idempotency_key,
    _job_key,
    _memory_namespace_key,
    _namespace_job_is_active,
    _ns_key,
    _org_active_key,
    _push_to_ingest_queue,
    _queue_key_for_payload,
    _reserve_key,
    _resolve_ingest_queue_mode,
    _resolve_queue_key,
    _validate_idempotency_storage_key,
    org_ingest_dlq_key,
    queue_enabled,
    resolve_ingest_queue_keys,
)
from local_rag.logger import log

_IDEMPOTENCY_MEMORY: dict[str, tuple[str, float]] = {}
_IDEMPOTENCY_MEMORY_LOCK = threading.Lock()
_ORG_ACTIVE_LOCAL: dict[str, set[str]] = {}
_ORG_ACTIVE_LOCAL_LOCK = threading.Lock()
_MEMORY_NAMESPACE_JOBS: dict[str, IngestJobRecord] = {}
_MEMORY_NAMESPACE_LOCK = threading.Lock()


def _redis_client():
    import redis

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    return redis.from_url(url, decode_responses=True)


def _redis_available() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


def _memory_namespace_job(namespace: str, org_id: str | None = None) -> IngestJobRecord | None:
    if org_id:
        return _MEMORY_NAMESPACE_JOBS.get(_memory_namespace_key(org_id, namespace))
    for record in _MEMORY_NAMESPACE_JOBS.values():
        if record.namespace == namespace:
            return record
    return None


def register_org_active_job(org_id: str, namespace: str) -> None:
    oid = (org_id or "").strip()
    ns = (namespace or "").strip()
    if not oid or not ns:
        return
    with _ORG_ACTIVE_LOCAL_LOCK:
        _ORG_ACTIVE_LOCAL.setdefault(oid, set()).add(ns)
    if not _redis_available():
        return
    try:
        client = _redis_client()
        client.sadd(_org_active_key(oid), ns)
    except Exception as exc:
        log.warning("Failed to register org active ingest job org=%s ns=%s error=%s", oid, ns, exc)


def unregister_org_active_job(org_id: str, namespace: str) -> None:
    oid = (org_id or "").strip()
    ns = (namespace or "").strip()
    if not oid or not ns:
        return
    with _ORG_ACTIVE_LOCAL_LOCK:
        active = _ORG_ACTIVE_LOCAL.get(oid)
        if active is not None:
            active.discard(ns)
            if not active:
                _ORG_ACTIVE_LOCAL.pop(oid, None)
    if not _redis_available():
        return
    try:
        client = _redis_client()
        client.srem(_org_active_key(oid), ns)
    except Exception as exc:
        log.warning("Failed to unregister org active ingest job org=%s ns=%s error=%s", oid, ns, exc)


def count_org_active_jobs(org_id: str) -> int:
    oid = (org_id or "").strip()
    if not oid:
        return 0
    if _redis_available():
        try:
            client = _redis_client()
            return int(client.scard(_org_active_key(oid)) or 0)
        except Exception:
            pass
    with _ORG_ACTIVE_LOCAL_LOCK:
        return len(_ORG_ACTIVE_LOCAL.get(oid, set()))


def try_acquire_org_concurrency(org_id: str, namespace: str, max_concurrent: int) -> bool:
    from api.jobs.ingest_org_slot import release_local_org_slot, reserve_redis_org_slot

    oid = (org_id or "").strip()
    ns = (namespace or "").strip()
    if not oid or not ns:
        return True
    with _ORG_ACTIVE_LOCAL_LOCK:
        active = _ORG_ACTIVE_LOCAL.setdefault(oid, set())
        if ns in active:
            return True
        if len(active) >= max_concurrent:
            return False
        active.add(ns)
    if _redis_available():
        try:
            reserved = reserve_redis_org_slot(_redis_client(), _org_active_key(oid), ns, max_concurrent)
        except Exception:
            log.warning(
                "Org concurrency check failed (Redis error) — reservation refused org=%s ns=%s",
                oid,
                ns,
                exc_info=True,
            )
            release_local_org_slot(_ORG_ACTIVE_LOCAL, _ORG_ACTIVE_LOCAL_LOCK, oid, ns)
            return False
        if not reserved:
            release_local_org_slot(_ORG_ACTIVE_LOCAL, _ORG_ACTIVE_LOCAL_LOCK, oid, ns)
        return reserved
    return True


def try_reserve_ingest_namespace(namespace: str, *, org_id: str | None) -> IngestJobRecord | None:
    """Atomically reserve a namespace for a new queued ingest job."""
    ns = (namespace or "").strip()
    if not ns:
        return None
    if not _redis_available():
        with _MEMORY_NAMESPACE_LOCK:
            mem_key = _memory_namespace_key(org_id, ns)
            existing = _MEMORY_NAMESPACE_JOBS.get(mem_key)
            if _namespace_job_is_active(existing):
                return None
            job_id = uuid.uuid4().hex
            record = IngestJobRecord(
                job_id=job_id,
                namespace=ns,
                org_id=org_id,
                status="queued",
                payload={},
            )
            _MEMORY_NAMESPACE_JOBS[mem_key] = record
        log.info("Ingest job reserved ns=%s job_id=%s org=%s", ns, job_id, org_id)
        return record
    try:
        client = _redis_client()
        existing_id = client.get(_ns_key(ns, org_id))
        if existing_id:
            existing = ingest_job_repository.get(str(existing_id))
            if _namespace_job_is_active(existing):
                return None
        if not client.set(_reserve_key(ns, org_id), "1", nx=True, ex=7200):
            return None
    except Exception:
        log.warning("Ingest namespace reservation failed (Redis error) ns=%s org=%s", ns, org_id)
        return None
    job_id = uuid.uuid4().hex
    record = IngestJobRecord(
        job_id=job_id,
        namespace=ns,
        org_id=org_id,
        status="queued",
        payload={},
    )
    try:
        client = _redis_client()
        client.set(_job_key(job_id), json.dumps(record.to_dict()))
        client.set(_ns_key(ns, org_id), job_id)
        client.set(_reserve_key(ns, org_id), job_id, ex=7200)
    except Exception:
        log.error("Ingest job record creation failed ns=%s job_id=%s org=%s", ns, job_id, org_id, exc_info=True)
        release_ingest_reservation(ns, org_id=org_id)
        return None
    log.info("Ingest job reserved ns=%s job_id=%s org=%s", ns, job_id, org_id)
    return record


def enqueue_reserved_ingest_job(record: IngestJobRecord, payload: dict[str, Any]) -> None:
    record.payload = payload
    record.project_id = payload.get("project_id")
    record.org_id = payload.get("org_id")
    ingest_job_repository.update(record)
    org_id = str(payload.get("org_id") or "").strip()
    queue_key = _queue_key_for_payload(payload)
    try:
        client = _redis_client()
        _push_to_ingest_queue(
            client,
            queue_key=queue_key,
            job_id=record.job_id,
            namespace=record.namespace,
        )
    except Exception:
        log.error(
            "Ingest enqueue failed ns=%s job_id=%s org=%s",
            record.namespace,
            record.job_id,
            org_id,
            exc_info=True,
        )
        release_ingest_reservation(record.namespace, org_id=record.org_id or org_id or None)
        raise


def release_ingest_reservation(namespace: str, *, org_id: str | None) -> None:
    ns = (namespace or "").strip()
    if not ns:
        return
    unregister_org_active_job(org_id or "", ns)
    with _MEMORY_NAMESPACE_LOCK:
        _MEMORY_NAMESPACE_JOBS.pop(_memory_namespace_key(org_id, ns), None)
    if not _redis_available():
        return
    try:
        client = _redis_client()
        client.delete(_reserve_key(ns, org_id))
        client.delete(_cancel_key(ns, org_id))
    except Exception:
        pass


def finalize_ingest_reservation(namespace: str, *, org_id: str | None) -> None:
    """Release org concurrency and reservation markers after job completion."""
    release_ingest_reservation(namespace, org_id=org_id)


def set_ingest_cancel_requested(namespace: str, *, org_id: str | None = None) -> None:
    ns = (namespace or "").strip()
    if not ns or not _redis_available():
        return
    try:
        client = _redis_client()
        client.set(_cancel_key(ns, org_id), "1", ex=7200)
    except Exception:
        pass


def is_ingest_cancel_requested(namespace: str, *, org_id: str | None = None) -> bool:
    ns = (namespace or "").strip()
    if not ns or not _redis_available():
        return False
    try:
        client = _redis_client()
        return bool(client.get(_cancel_key(ns, org_id)))
    except Exception:
        return False


def clear_ingest_cancel_requested(namespace: str, *, org_id: str | None = None) -> None:
    ns = (namespace or "").strip()
    if not ns or not _redis_available():
        return
    try:
        client = _redis_client()
        client.delete(_cancel_key(ns, org_id))
    except Exception:
        pass


IngestCancelResult = Literal["cancelling", "not_active", "signal_failed"]


def _mark_queued_job_cancelled(record, ns: str) -> None:
    record.status = "cancelled"
    record.finished_at = time.time()
    if _redis_available():
        ingest_job_repository.update(record)
    else:
        with _MEMORY_NAMESPACE_LOCK:
            mem_key = _memory_namespace_key(record.org_id, ns)
            _MEMORY_NAMESPACE_JOBS[mem_key] = record
    release_ingest_reservation(ns, org_id=record.org_id)
    log.info("Ingest job cancelled (was queued) ns=%s job_id=%s org=%s", ns, record.job_id, record.org_id)


def _signal_ingest_cancel(ns: str, org_id: str | None) -> IngestCancelResult:
    try:
        if org_id:
            set_ingest_cancel_requested(ns, org_id=org_id)
        else:
            set_ingest_cancel_requested(ns)
    except Exception:
        log.warning("Failed to set ingest cancel flag ns=%s org=%s", ns, org_id, exc_info=True)
        return "signal_failed"
    return "cancelling"


def _resolve_active_cancel_record(ns: str, org_id: str | None) -> object | None:
    from api.ingest_jobs import job_store

    if _redis_available():
        record = ingest_job_repository.get_namespace_job(ns, org_id=org_id)
        if record is None or not _namespace_job_is_active(record):
            return job_store.request_cancel(ns)
        return record
    local_cancelled = job_store.request_cancel(ns)
    with _MEMORY_NAMESPACE_LOCK:
        record = _memory_namespace_job(ns, org_id=org_id)
    if record is None or not _namespace_job_is_active(record):
        return local_cancelled
    return record


def _begin_ingest_cancel(ns: str, org_id: str | None) -> tuple[object | None, IngestCancelResult | None]:
    resolved = _resolve_active_cancel_record(ns, org_id)
    if isinstance(resolved, bool):
        return None, "cancelling" if resolved else "not_active"
    signal = _signal_ingest_cancel(ns, org_id)
    if signal != "cancelling":
        return resolved, signal
    return resolved, None


def request_ingest_cancel(namespace: str, *, org_id: str | None = None) -> IngestCancelResult:
    """Request cancellation for in-process or queued/running Redis ingest jobs."""
    ns = (namespace or "").strip()
    if not ns:
        return "not_active"
    record, early_result = _begin_ingest_cancel(ns, org_id)
    if early_result is not None:
        return early_result
    if record.status == "queued":
        _mark_queued_job_cancelled(record, ns)
    return "cancelling"


def get_ingest_idempotency_job_id(storage_key: str) -> str | None:
    key = (storage_key or "").strip()
    if not key:
        return None
    _validate_idempotency_storage_key(key)
    if _redis_available():
        try:
            client = _redis_client()
            value = client.get(_idempotency_key(key))
            return str(value).strip() if value else None
        except Exception:
            return None
    now = time.time()
    with _IDEMPOTENCY_MEMORY_LOCK:
        entry = _IDEMPOTENCY_MEMORY.get(key)
        if entry is None:
            return None
        job_id, expires_at = entry
        if expires_at <= now:
            _IDEMPOTENCY_MEMORY.pop(key, None)
            return None
        return job_id


def set_ingest_idempotency(storage_key: str, job_id: str, *, ttl_seconds: int) -> None:
    key = (storage_key or "").strip()
    value = (job_id or "").strip()
    if not key or not value:
        return
    _validate_idempotency_storage_key(key)
    if _redis_available():
        try:
            client = _redis_client()
            client.set(_idempotency_key(key), value, ex=max(60, ttl_seconds))
        except Exception:
            pass
        return
    with _IDEMPOTENCY_MEMORY_LOCK:
        _IDEMPOTENCY_MEMORY[key] = (value, time.time() + max(60, ttl_seconds))


def clear_ingest_idempotency(storage_key: str) -> None:
    key = (storage_key or "").strip()
    if not key:
        return
    if _redis_available():
        try:
            client = _redis_client()
            client.delete(_idempotency_key(key))
        except Exception:
            pass
    with _IDEMPOTENCY_MEMORY_LOCK:
        _IDEMPOTENCY_MEMORY.pop(key, None)


class IngestJobRepository:
    def create(self, namespace: str, payload: dict[str, Any]) -> IngestJobRecord:
        job_id = uuid.uuid4().hex
        record = IngestJobRecord(
            job_id=job_id,
            namespace=namespace,
            org_id=payload.get("org_id"),
            project_id=payload.get("project_id"),
            payload=payload,
        )
        client = _redis_client()
        client.set(_job_key(job_id), json.dumps(record.to_dict()))
        client.set(_ns_key(namespace, record.org_id), job_id)
        return record

    def get(self, job_id: str) -> IngestJobRecord | None:
        client = _redis_client()
        raw = client.get(_job_key(job_id))
        if not raw:
            return None
        data = json.loads(raw)
        return IngestJobRecord(
            job_id=data["job_id"],
            namespace=data["namespace"],
            org_id=data.get("org_id"),
            project_id=data.get("project_id"),
            status=data.get("status", "queued"),
            logs=data.get("logs") or [],
            progress=data.get("progress"),
            started_at=data.get("started_at"),
            finished_at=data.get("finished_at"),
            payload=data.get("payload") or {},
            attempts=int(data.get("attempts") or 0),
            last_error=data.get("last_error"),
        )

    def get_namespace_job(self, namespace: str, *, org_id: str | None = None) -> IngestJobRecord | None:
        client = _redis_client()
        expected_org = (org_id or "").strip()
        job_id = client.get(_ns_key(namespace, org_id))
        used_legacy = False
        if not job_id and expected_org:
            job_id = client.get(_ns_key(namespace))
            used_legacy = True
        if not job_id:
            return None
        record = self.get(str(job_id))
        if record is None:
            return None
        if expected_org and record.org_id and str(record.org_id).strip() != expected_org:
            if used_legacy:
                log.warning(
                    "[security] Blocked cross-org legacy ingest job lookup ns=%s requested_org=%s record_org=%s",
                    namespace,
                    expected_org,
                    record.org_id,
                )
            return None
        return record

    def update(self, record: IngestJobRecord) -> None:
        client = _redis_client()
        client.set(_job_key(record.job_id), json.dumps(record.to_dict()))


ingest_job_repository = IngestJobRepository()


def enqueue_ingest_job(namespace: str, payload: dict[str, Any]) -> IngestJobRecord:
    record = ingest_job_repository.create(namespace, payload)
    queue_key = _queue_key_for_payload(payload)
    client = _redis_client()
    _push_to_ingest_queue(
        client,
        queue_key=queue_key,
        job_id=record.job_id,
        namespace=namespace,
    )
    return record


def lookup_ingest_job_snapshot(job_id: str, *, org_id: str | None = None) -> dict[str, Any] | None:
    """Return live job status for idempotent replay (Redis queue or in-process store)."""
    jid = (job_id or "").strip()
    expected_org = (org_id or "").strip()
    if not jid:
        return None
    if _redis_available():
        try:
            record = ingest_job_repository.get(jid)
            if record is not None:
                if expected_org and record.org_id and str(record.org_id).strip() != expected_org:
                    return None
                return {
                    "job_id": record.job_id,
                    "status": record.status,
                    "running": record.status in ("running", "queued", "starting", "paused"),
                    "progress": record.progress,
                    "last_error": record.last_error,
                    "attempts": record.attempts,
                }
        except Exception:
            pass
    if jid.startswith("inprocess:"):
        namespace = jid.split(":", 1)[1].strip()
        if namespace:
            from api.ingest_jobs import job_store

            job, lock = job_store.namespace(namespace)
            with lock:
                return {
                    "job_id": jid,
                    "status": str(job.get("status") or "idle"),
                    "running": bool(job.get("running")),
                    "progress": job.get("progress"),
                    "last_error": job.get("error_code"),
                }
    with _MEMORY_NAMESPACE_LOCK:
        for record in _MEMORY_NAMESPACE_JOBS.values():
            if record.job_id == jid:
                if expected_org and record.org_id and str(record.org_id).strip() != expected_org:
                    return None
                return {
                    "job_id": record.job_id,
                    "status": record.status,
                    "running": record.status in ("running", "queued", "starting", "paused"),
                    "progress": record.progress,
                    "last_error": record.last_error,
                    "attempts": record.attempts,
                }
    return None


# Compatibility re-exports from sibling modules
from api.jobs.ingest_queue_dlq import (  # noqa: E402, F401
    _MEMORY_DLQ,
    _MEMORY_DLQ_LOCK,
    _dlq_entry,
    _list_all_redis_dlq_entries,
    _list_memory_dlq_entries,
    _list_redis_dlq_for_org,
    _parse_dlq_entries,
    handle_ingest_job_failure,
    ingest_max_attempts,
    ingest_queue_depth,
    ingest_webhook_retry_depth,
    list_dlq_entries,
    move_job_to_dlq,
    record_memory_dlq_entry,
    requeue_dlq_job,
    requeue_job_record,
)
from api.jobs.ingest_queue_lifecycle import (  # noqa: E402, F401
    clear_ingest_heartbeat,
    ingest_job_timeout_seconds,
    reconcile_stale_running_jobs,
    touch_ingest_heartbeat,
)
