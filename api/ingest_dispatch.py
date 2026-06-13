"""Dispatch ingest jobs to in-process threads or Redis queue."""

from __future__ import annotations

import os
from typing import Callable

from api.ingest_threads import start_ingest_thread
from api.jobs.ingest_queue import enqueue_ingest_job, ingest_job_repository, queue_enabled
from local_rag.logger import log


def dispatch_ingest(
    *,
    namespace: str,
    thread_target: Callable[..., None],
    thread_args: tuple,
    thread_name: str,
    queue_payload: dict,
) -> dict:
    if queue_enabled() and os.getenv("REDIS_URL", "").strip():
        if not queue_payload:
            raise ValueError("queue_payload must be non-empty when ingest queue is enabled")
        record = enqueue_ingest_job(namespace, queue_payload)
        log.info("Ingest job queued namespace=%s job_id=%s", namespace, record.job_id)
        return {"status": "queued", "job_id": record.job_id, "queue": True}
    log.info("Ingest job dispatched as thread namespace=%s thread=%s", namespace, thread_name)
    start_ingest_thread(thread_target, thread_args, name=thread_name)
    return {"status": "started", "queue": False}


def get_job_snapshot(
    namespace: str,
    fallback_job: dict,
    lock,
    *,
    org_id: str | None = None,
) -> dict:
    if queue_enabled() and os.getenv("REDIS_URL", "").strip():
        record = ingest_job_repository.get_namespace_job(namespace, org_id=org_id)
        if record is not None:
            return record.to_dict()
    with lock:
        return dict(fallback_job)


def ingest_job_is_running(
    namespace: str,
    fallback_job: dict,
    lock,
    *,
    org_id: str | None = None,
) -> bool:
    """Running state from Redis when queued, else in-process job dict."""
    snapshot = get_job_snapshot(namespace, fallback_job, lock, org_id=org_id)
    return bool(snapshot.get("running"))
