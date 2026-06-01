"""Dispatch ingest jobs to in-process threads or Redis queue."""

from __future__ import annotations

import os
from typing import Callable

from api.ingest_threads import start_ingest_thread
from api.jobs.ingest_queue import enqueue_ingest_job, ingest_job_repository, queue_enabled


def dispatch_ingest(
    *,
    namespace: str,
    thread_target: Callable[..., None],
    thread_args: tuple,
    thread_name: str,
    queue_payload: dict,
) -> dict:
    if queue_enabled() and os.getenv("REDIS_URL", "").strip():
        record = enqueue_ingest_job(namespace, queue_payload)
        return {"status": "queued", "job_id": record.job_id, "queue": True}
    start_ingest_thread(thread_target, thread_args, name=thread_name)
    return {"status": "started", "queue": False}


def get_job_snapshot(namespace: str, fallback_job: dict, lock) -> dict:
    if queue_enabled() and os.getenv("REDIS_URL", "").strip():
        record = ingest_job_repository.get_namespace_job(namespace)
        if record is not None:
            return record.to_dict()
    with lock:
        return dict(fallback_job)


def ingest_job_is_running(namespace: str, fallback_job: dict, lock) -> bool:
    """Running state from Redis when queued, else in-process job dict."""
    snapshot = get_job_snapshot(namespace, fallback_job, lock)
    return bool(snapshot.get("running"))
