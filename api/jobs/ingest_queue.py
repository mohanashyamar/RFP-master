"""Durable ingest job storage and queue dispatch."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from local_rag.logger import log
from local_rag.runtime.tenant_namespace import org_ingest_queue_key, resolve_tenant_namespace

IngestJobStatus = Literal[
    "idle",
    "queued",
    "scheduled",
    "running",
    "starting",
    "done",
    "partial",
    "error",
    "cancelled",
    "paused",
]

INGEST_QUEUE_KEY = "ingest:queue"
INGEST_QUEUES_SET_KEY = "ingest:queues"
INGEST_DLQ_KEY = "ingest:dlq"
INGEST_IDEMPOTENCY_PREFIX = "ingest:idempotency:"
INGEST_CANCEL_PREFIX = "ingest:cancel:"
INGEST_RESERVE_PREFIX = "ingest:reserve:"
INGEST_ORG_ACTIVE_PREFIX = "ingest:org:active:"
_DEFAULT_MAX_ATTEMPTS = 3
_IDEMPOTENCY_MEMORY: dict[str, tuple[str, float]] = {}
_IDEMPOTENCY_MEMORY_LOCK = threading.Lock()
_ORG_ACTIVE_LOCAL: dict[str, set[str]] = {}
_ORG_ACTIVE_LOCAL_LOCK = threading.Lock()
_MEMORY_NAMESPACE_JOBS: dict[str, IngestJobRecord] = {}
_MEMORY_NAMESPACE_LOCK = threading.Lock()
_MEMORY_DLQ: dict[str, list[dict[str, Any]]] = {}
_MEMORY_DLQ_LOCK = threading.Lock()


@dataclass
class IngestJobRecord:
    job_id: str
    namespace: str
    org_id: str | None = None
    project_id: str | None = None
    status: IngestJobStatus = "queued"
    logs: list[str] = field(default_factory=list)
    progress: dict[str, Any] | None = None
    started_at: float | None = None
    finished_at: float | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    attempts: int = 0
    last_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "namespace": self.namespace,
            "org_id": self.org_id,
            "project_id": self.project_id,
            "running": self.status in ("running", "queued", "starting"),
            "status": self.status,
            "logs": self.logs,
            "progress": self.progress,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "payload": self.payload,
            "attempts": self.attempts,
            "last_error": self.last_error,
        }


def _resolve_ingest_queue_mode() -> str:
    from local_rag.retrieval.adaptive_policy import parse_adaptive_mode_env

    explicit = os.getenv("INGEST_QUEUE_MODE", "").strip() or None
    legacy = os.getenv("INGEST_QUEUE_ENABLED")
    try:
        from local_rag.runtime_config.access import active_rag_config

        default_mode = active_rag_config().ingest.ingest_queue_mode
    except Exception:
        default_mode = "auto"
    return parse_adaptive_mode_env(explicit, legacy, default=default_mode)


def queue_enabled() -> bool:
    from local_rag.retrieval.adaptive_policy import ingest_queue_active

    return ingest_queue_active(_resolve_ingest_queue_mode())


def _redis_client():
    import redis

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    return redis.from_url(url, decode_responses=True)


def resolve_ingest_queue_keys(client) -> list[str]:
    """Return Redis list keys the ingest worker should consume (high before standard)."""
    from api.jobs.ingest_priority import resolve_worker_queue_keys

    tenant_org = resolve_tenant_namespace()
    return resolve_worker_queue_keys(client, tenant_org=tenant_org or None)


def _job_key(job_id: str) -> str:
    return f"ingest:job:{job_id}"


def _ns_key(namespace: str, org_id: str | None = None) -> str:
    ns = (namespace or "").strip()
    oid = (org_id or "").strip()
    if oid:
        return f"ingest:ns:{oid}:{ns}"
    return f"ingest:ns:{ns}"


def _reserve_key(namespace: str) -> str:
    return f"{INGEST_RESERVE_PREFIX}{namespace}"


def _cancel_key(namespace: str) -> str:
    return f"{INGEST_CANCEL_PREFIX}{namespace}"


def _org_active_key(org_id: str) -> str:
    return f"{INGEST_ORG_ACTIVE_PREFIX}{org_id}"


def _memory_namespace_key(org_id: str | None, namespace: str) -> str:
    oid = (org_id or "").strip()
    ns = (namespace or "").strip()
    return f"{oid}:{ns}" if oid else ns


def _memory_namespace_job(namespace: str, org_id: str | None = None) -> IngestJobRecord | None:
    if org_id:
        return _MEMORY_NAMESPACE_JOBS.get(_memory_namespace_key(org_id, namespace))
    for record in _MEMORY_NAMESPACE_JOBS.values():
        if record.namespace == namespace:
            return record
    return None


def org_ingest_dlq_key(org_id: str | None) -> str:
    oid = (org_id or "").strip()
    return f"ingest:dlq:{oid}" if oid else INGEST_DLQ_KEY


def _resolve_queue_key(org_id: str | None) -> str:
    oid = (org_id or "").strip()
    return org_ingest_queue_key(oid) if oid else INGEST_QUEUE_KEY


def _push_to_ingest_queue(client, *, queue_key: str, job_id: str, namespace: str) -> None:
    client.sadd(INGEST_QUEUES_SET_KEY, queue_key)
    client.lpush(
        queue_key,
        json.dumps({"job_id": job_id, "namespace": namespace}),
    )


def _idempotency_key(storage_key: str) -> str:
    return f"{INGEST_IDEMPOTENCY_PREFIX}{storage_key}"


def _namespace_job_is_active(record: IngestJobRecord | None) -> bool:
    return record is not None and record.status in (
        "queued",
        "scheduled",
        "running",
        "starting",
        "paused",
    )


def register_org_active_job(org_id: str, namespace: str) -> None:
    oid = (org_id or "").strip()
    ns = (namespace or "").strip()
    if not oid or not ns:
        return
    with _ORG_ACTIVE_LOCAL_LOCK:
        _ORG_ACTIVE_LOCAL.setdefault(oid, set()).add(ns)
    if not os.getenv("REDIS_URL", "").strip():
        return
    try:
        client = _redis_client()
        client.sadd(_org_active_key(oid), ns)
    except Exception as exc:
        log.warning(
            "Failed to register org active ingest job org=%s ns=%s error=%s",
            oid,
            ns,
            exc,
        )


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
    if not os.getenv("REDIS_URL", "").strip():
        return
    try:
        client = _redis_client()
        client.srem(_org_active_key(oid), ns)
    except Exception as exc:
        log.warning(
            "Failed to unregister org active ingest job org=%s ns=%s error=%s",
            oid,
            ns,
            exc,
        )


def count_org_active_jobs(org_id: str) -> int:
    oid = (org_id or "").strip()
    if not oid:
        return 0
    if os.getenv("REDIS_URL", "").strip():
        try:
            client = _redis_client()
            return int(client.scard(_org_active_key(oid)) or 0)
        except Exception:
            pass
    with _ORG_ACTIVE_LOCAL_LOCK:
        return len(_ORG_ACTIVE_LOCAL.get(oid, set()))


def _reserve_redis_org_slot(oid: str, ns: str, max_concurrent: int) -> bool:
    client = _redis_client()
    key = _org_active_key(oid)
    if client.sismember(key, ns):
        return True
    if int(client.scard(key) or 0) >= max_concurrent:
        with _ORG_ACTIVE_LOCAL_LOCK:
            active = _ORG_ACTIVE_LOCAL.get(oid, set())
            active.discard(ns)
            if not active:
                _ORG_ACTIVE_LOCAL.pop(oid, None)
        return False
    client.sadd(key, ns)
    return True


def try_acquire_org_concurrency(org_id: str, namespace: str, max_concurrent: int) -> bool:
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
    if os.getenv("REDIS_URL", "").strip():
        try:
            return _reserve_redis_org_slot(oid, ns, max_concurrent)
        except Exception:
            log.warning(
                "Org concurrency check failed (Redis error) — limit may be bypassed org=%s ns=%s",
                oid, ns, exc_info=True,
            )
    return True


def _redis_available() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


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
        if not client.set(_reserve_key(ns), "1", nx=True, ex=7200):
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
        client.set(_reserve_key(ns), job_id, ex=7200)
    except Exception:
        log.error("Ingest job record creation failed ns=%s job_id=%s org=%s", ns, job_id, org_id, exc_info=True)
        release_ingest_reservation(ns, org_id=org_id)
        return None
    log.info("Ingest job reserved ns=%s job_id=%s org=%s", ns, job_id, org_id)
    return record


def _queue_key_for_payload(payload: dict[str, Any]) -> str:
    from api.jobs.ingest_priority import ingest_queue_key_for_priority, normalize_ingest_priority

    org_id = str(payload.get("org_id") or "").strip() or None
    priority = normalize_ingest_priority(str(payload.get("priority") or ""))
    return ingest_queue_key_for_priority(org_id=org_id, priority=priority)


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
        client.delete(_reserve_key(ns))
        client.delete(_cancel_key(ns))
    except Exception:
        pass


def finalize_ingest_reservation(namespace: str, *, org_id: str | None) -> None:
    """Release org concurrency and reservation markers after job completion."""
    release_ingest_reservation(namespace, org_id=org_id)


def set_ingest_cancel_requested(namespace: str) -> None:
    ns = (namespace or "").strip()
    if not ns:
        return
    if os.getenv("REDIS_URL", "").strip():
        try:
            client = _redis_client()
            client.set(_cancel_key(ns), "1", ex=7200)
        except Exception:
            pass


def is_ingest_cancel_requested(namespace: str) -> bool:
    ns = (namespace or "").strip()
    if not ns:
        return False
    if not os.getenv("REDIS_URL", "").strip():
        return False
    try:
        client = _redis_client()
        return bool(client.get(_cancel_key(ns)))
    except Exception:
        return False


def clear_ingest_cancel_requested(namespace: str) -> None:
    ns = (namespace or "").strip()
    if not ns or not os.getenv("REDIS_URL", "").strip():
        return
    try:
        client = _redis_client()
        client.delete(_cancel_key(ns))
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


class IdempotencyScopeError(ValueError):
    """Idempotency storage key is not scoped to org_id:project_id."""


def _validate_idempotency_storage_key(key: str) -> None:
    parts = key.split(":", 2)
    if len(parts) >= 3 and parts[0] and parts[1]:
        return
    raise IdempotencyScopeError(
        f"Idempotency key must be scoped as org_id:project_id:digest (got {key[:64]!r})."
    )


def get_ingest_idempotency_job_id(storage_key: str) -> str | None:
    key = (storage_key or "").strip()
    if not key:
        return None
    _validate_idempotency_storage_key(key)
    if os.getenv("REDIS_URL", "").strip():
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
    if os.getenv("REDIS_URL", "").strip():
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
    if os.getenv("REDIS_URL", "").strip():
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
        job_id = client.get(_ns_key(namespace, org_id))
        if not job_id and org_id:
            job_id = client.get(_ns_key(namespace))
        if not job_id:
            return None
        return self.get(str(job_id))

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
    record.status = "error"
    record.last_error = error
    record.finished_at = time.time()
    ingest_job_repository.update(record)
    finalize_ingest_reservation(record.namespace, org_id=record.org_id)
    client = _redis_client()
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
    record.status = "queued"
    ingest_job_repository.update(record)
    client = _redis_client()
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
        record.namespace, record.job_id, record.attempts, ingest_max_attempts(), error,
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


def lookup_ingest_job_snapshot(job_id: str) -> dict[str, Any] | None:
    """Return live job status for idempotent replay (Redis queue or in-process store)."""
    jid = (job_id or "").strip()
    if not jid:
        return None
    if _redis_available():
        try:
            record = ingest_job_repository.get(jid)
            if record is not None:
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
                return {
                    "job_id": record.job_id,
                    "status": record.status,
                    "running": record.status in ("running", "queued", "starting", "paused"),
                    "progress": record.progress,
                    "last_error": record.last_error,
                    "attempts": record.attempts,
                }
    return None


def ingest_queue_depth(*, org_id: str | None = None) -> int:
    if not _redis_available():
        with _MEMORY_NAMESPACE_LOCK:
            if org_id:
                oid = org_id.strip()
                return sum(1 for key, rec in _MEMORY_NAMESPACE_JOBS.items() if key.startswith(f"{oid}:") and rec.status == "queued")
            return sum(1 for rec in _MEMORY_NAMESPACE_JOBS.values() if rec.status == "queued")
    try:
        client = _redis_client()
        queue_key = _resolve_queue_key(org_id)
        return int(client.llen(queue_key) or 0)
    except Exception:
        return 0


def ingest_webhook_retry_depth() -> int:
    if not _redis_available():
        from api.jobs.ingest_webhooks import memory_webhook_retry_depth

        return memory_webhook_retry_depth()
    try:
        client = _redis_client()
        return int(client.llen("ingest:webhook:retry") or 0)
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
    return _parse_dlq_entries(client.lrange(org_ingest_dlq_key(org_id), 0, capped))


def _list_all_redis_dlq_entries(client, limit: int) -> list[dict[str, Any]]:
    entries = _parse_dlq_entries(client.lrange(INGEST_DLQ_KEY, 0, limit))
    for key in sorted(client.scan_iter(match="ingest:dlq:*", count=50)):
        if key == INGEST_DLQ_KEY:
            continue
        entries.extend(_parse_dlq_entries(client.lrange(key, 0, limit)))
        if len(entries) >= limit:
            break
    return entries[:limit]


def list_dlq_entries(*, org_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    capped = max(1, min(limit, 200))
    if not _redis_available():
        return _list_memory_dlq_entries(org_id, capped)
    client = _redis_client()
    if org_id:
        return _list_redis_dlq_for_org(client, org_id, capped)
    return _list_all_redis_dlq_entries(client, limit)


def requeue_dlq_job(job_id: str, *, org_id: str | None = None) -> bool:
    if not _redis_available():
        return False
    client = _redis_client()
    dlq_keys = [org_ingest_dlq_key(org_id)] if org_id else [INGEST_DLQ_KEY]
    if not org_id:
        dlq_keys.extend(sorted(k for k in client.scan_iter(match="ingest:dlq:*", count=50) if k != INGEST_DLQ_KEY))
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
            client.lrem(dlq_key, 1, raw)
            record = ingest_job_repository.get(job_id)
            if record is None:
                log.error("DLQ requeue failed: job record not found job_id=%s", job_id)
                return False
            record.attempts = 0
            record.last_error = None
            record.status = "queued"
            record.finished_at = None
            requeue_job_record(record, queue_key=_resolve_queue_key(record.org_id))
            log.info("DLQ job requeued job_id=%s ns=%s org=%s", job_id, record.namespace, record.org_id)
            return True
    return False


from api.jobs.ingest_queue_lifecycle import (  # noqa: E402
    clear_ingest_heartbeat,
    ingest_job_timeout_seconds,
    reconcile_stale_running_jobs,
    touch_ingest_heartbeat,
)
