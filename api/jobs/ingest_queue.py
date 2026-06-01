"""Durable ingest job storage and queue dispatch."""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

IngestJobStatus = Literal["idle", "queued", "running", "done", "error", "cancelled"]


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "namespace": self.namespace,
            "org_id": self.org_id,
            "project_id": self.project_id,
            "running": self.status in ("running", "queued"),
            "status": self.status,
            "logs": list(self.logs),
            "progress": self.progress,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "payload": self.payload,
        }


def queue_enabled() -> bool:
    return os.getenv("INGEST_QUEUE_ENABLED", "").strip().lower() in {"1", "true", "yes"}


def _redis_client():
    import redis

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    return redis.from_url(url, decode_responses=True)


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
            status="queued",
            payload=payload,
        )
        client = _redis_client()
        client.set(_job_key(job_id), json.dumps(record.to_dict()))
        client.set(_ns_key(namespace), job_id)
        return record

    def get(self, job_id: str) -> IngestJobRecord | None:
        raw = _redis_client().get(_job_key(job_id))
        if not raw:
            return None
        data = json.loads(raw)
        return IngestJobRecord(
            job_id=data["job_id"],
            namespace=data["namespace"],
            org_id=data.get("org_id"),
            project_id=data.get("project_id"),
            status=data.get("status", "idle"),
            logs=list(data.get("logs") or []),
            progress=data.get("progress"),
            started_at=data.get("started_at"),
            finished_at=data.get("finished_at"),
            payload=dict(data.get("payload") or {}),
        )

    def get_namespace_job(self, namespace: str) -> IngestJobRecord | None:
        job_id = _redis_client().get(_ns_key(namespace))
        if not job_id:
            return None
        return self.get(str(job_id))

    def update(self, record: IngestJobRecord) -> None:
        _redis_client().set(_job_key(record.job_id), json.dumps(record.to_dict()))

    def append_log(self, job_id: str, line: str) -> None:
        record = self.get(job_id)
        if record is None:
            return
        record.logs.append(line)
        self.update(record)


ingest_job_repository = IngestJobRepository()


def enqueue_ingest_job(namespace: str, payload: dict[str, Any]) -> IngestJobRecord:
    record = ingest_job_repository.create(namespace, payload)
    queue_name = str(payload.get("org_id") or payload.get("project_id") or namespace or "default")
    client = _redis_client()
    client.rpush(
        f"ingest:queue:{queue_name}",
        json.dumps({"job_id": record.job_id, "namespace": namespace}),
    )
    client.sadd("ingest:queues", f"ingest:queue:{queue_name}")
    return record
