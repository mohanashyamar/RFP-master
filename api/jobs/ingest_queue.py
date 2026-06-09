"""Durable ingest job storage and queue dispatch."""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from local_rag.runtime.tenant_namespace import org_ingest_queue_key, resolve_tenant_namespace

IngestJobStatus = Literal["idle", "queued", "running", "done", "error", "cancelled"]

INGEST_QUEUE_KEY = "ingest:queue"
INGEST_QUEUES_SET_KEY = "ingest:queues"
INGEST_DLQ_KEY = "ingest:dlq"
_DEFAULT_MAX_ATTEMPTS = 3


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
            "running": self.status in ("running", "queued"),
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
    """Return Redis list keys the ingest worker should consume."""
    tenant_org = resolve_tenant_namespace()
    if tenant_org:
        queue_key = org_ingest_queue_key(tenant_org)
        client.sadd(INGEST_QUEUES_SET_KEY, queue_key)
        return [queue_key]
    keys = sorted(client.smembers(INGEST_QUEUES_SET_KEY) or [])
    return keys if keys else [INGEST_QUEUE_KEY]


def _job_key(job_id: str) -> str:
    return f"ingest:job:{job_id}"


def _ns_key(namespace: str) -> str:
    return f"ingest:ns:{namespace}"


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
        client.set(_ns_key(namespace), job_id)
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

    def get_namespace_job(self, namespace: str) -> IngestJobRecord | None:
        client = _redis_client()
        job_id = client.get(_ns_key(namespace))
        if not job_id:
            return None
        return self.get(job_id)

    def update(self, record: IngestJobRecord) -> None:
        client = _redis_client()
        client.set(_job_key(record.job_id), json.dumps(record.to_dict()))


ingest_job_repository = IngestJobRepository()


def enqueue_ingest_job(namespace: str, payload: dict[str, Any]) -> IngestJobRecord:
    record = ingest_job_repository.create(namespace, payload)
    client = _redis_client()
    org_id = str(payload.get("org_id") or "").strip()
    queue_key = org_ingest_queue_key(org_id) if org_id else INGEST_QUEUE_KEY
    client.sadd(INGEST_QUEUES_SET_KEY, INGEST_QUEUE_KEY)
    client.sadd(INGEST_QUEUES_SET_KEY, queue_key)
    client.lpush(
        queue_key,
        json.dumps({"job_id": record.job_id, "namespace": namespace}),
    )
    if queue_key != INGEST_QUEUE_KEY:
        client.lpush(
            INGEST_QUEUE_KEY,
            json.dumps({"job_id": record.job_id, "namespace": namespace}),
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
    from local_rag.logger import log

    record.status = "error"
    record.last_error = error
    record.finished_at = time.time()
    ingest_job_repository.update(record)
    client = _redis_client()
    client.lpush(INGEST_DLQ_KEY, _dlq_entry(record, error=error))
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
    queue_key: str = INGEST_QUEUE_KEY,
) -> None:
    record.attempts += 1
    record.last_error = error
    if record.attempts >= ingest_max_attempts():
        move_job_to_dlq(record, error=error)
        return
    requeue_job_record(record, queue_key=queue_key)


def list_dlq_entries(*, limit: int = 50) -> list[dict[str, Any]]:
    client = _redis_client()
    raw_items = client.lrange(INGEST_DLQ_KEY, 0, max(0, limit - 1))
    entries: list[dict[str, Any]] = []
    for raw in raw_items:
        try:
            entries.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return entries


def requeue_dlq_job(job_id: str) -> bool:
    client = _redis_client()
    items = client.lrange(INGEST_DLQ_KEY, 0, -1)
    for raw in items:
        try:
            entry = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if str(entry.get("job_id")) != job_id:
            continue
        client.lrem(INGEST_DLQ_KEY, 1, raw)
        record = ingest_job_repository.get(job_id)
        if record is None:
            return False
        record.attempts = 0
        record.last_error = None
        record.status = "queued"
        record.finished_at = None
        requeue_job_record(record)
        return True
    return False
