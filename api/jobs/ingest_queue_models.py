"""Data models, constants, and Redis key helpers for ingest jobs."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Literal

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


class IdempotencyScopeError(ValueError):
    """Idempotency storage key is not scoped to org_id:project_id."""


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


def _reserve_key(namespace: str, org_id: str | None = None) -> str:
    ns = (namespace or "").strip()
    oid = (org_id or "").strip()
    if oid:
        return f"{INGEST_RESERVE_PREFIX}{oid}:{ns}"
    return f"{INGEST_RESERVE_PREFIX}{ns}"


def _cancel_key(namespace: str, org_id: str | None = None) -> str:
    ns = (namespace or "").strip()
    oid = (org_id or "").strip()
    if oid:
        return f"{INGEST_CANCEL_PREFIX}{oid}:{ns}"
    return f"{INGEST_CANCEL_PREFIX}{ns}"


def _org_active_key(org_id: str) -> str:
    return f"{INGEST_ORG_ACTIVE_PREFIX}{org_id}"


def _memory_namespace_key(org_id: str | None, namespace: str) -> str:
    oid = (org_id or "").strip()
    ns = (namespace or "").strip()
    return f"{oid}:{ns}" if oid else ns


def org_ingest_dlq_key(org_id: str | None) -> str:
    oid = (org_id or "").strip()
    return f"ingest:dlq:{oid}" if oid else INGEST_DLQ_KEY


def _resolve_queue_key(org_id: str | None) -> str:
    oid = (org_id or "").strip()
    return org_ingest_queue_key(oid) if oid else INGEST_QUEUE_KEY


def _queue_key_for_payload(payload: dict[str, Any]) -> str:
    from api.jobs.ingest_priority import ingest_queue_key_for_priority, normalize_ingest_priority

    org_id = str(payload.get("org_id") or "").strip() or None
    priority = normalize_ingest_priority(str(payload.get("priority") or ""))
    return ingest_queue_key_for_priority(org_id=org_id, priority=priority)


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


def _validate_idempotency_storage_key(key: str) -> None:
    parts = key.split(":", 2)
    if len(parts) >= 3 and parts[0] and parts[1]:
        return
    raise IdempotencyScopeError(
        f"Idempotency key must be scoped as org_id:project_id:digest (got {key[:64]!r})."
    )
