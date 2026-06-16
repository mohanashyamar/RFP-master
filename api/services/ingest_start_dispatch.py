"""Queue and in-process dispatch helpers for ingest start."""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable

from fastapi import HTTPException

from api.ingest_dispatch import dispatch_ingest
from api.jobs.ingest_queue import (
    enqueue_reserved_ingest_job,
    ingest_job_repository,
    release_ingest_reservation,
    try_reserve_ingest_namespace,
    unregister_org_active_job,
)


def build_ingest_start_payload(
    *,
    project_id: str,
    org_id: str,
    staged_paths: list[str],
    clean_first: bool,
    formats: list[str] | None,
    sweep_removed_sources: bool,
    success_hook: str,
    correlation_id: str | None,
    webhook_url: str | None,
    priority: str | None,
) -> dict[str, Any]:
    return {
        "project_id": project_id,
        "org_id": org_id,
        "staged_paths": staged_paths,
        "clean_first": clean_first,
        "formats": formats,
        "sweep_removed_sources": sweep_removed_sources,
        "phase": f"ingest:{project_id}",
        "success_hook": success_hook,
        "correlation_id": correlation_id,
        "webhook_url": (webhook_url or "").strip() or None,
        "priority": (priority or "standard").strip().lower(),
    }


def dispatch_queued_ingest_start(
    *,
    org_id: str,
    record: Any,
    payload: dict[str, Any],
    run_after_utc: str | None,
) -> dict[str, Any]:
    from api.jobs.ingest_scheduler import parse_run_after_utc, schedule_ingest_job

    run_at = parse_run_after_utc(run_after_utc)
    if run_at is not None and run_at > time.time() + 1.0:
        record.payload = payload
        record.project_id = payload["project_id"]
        record.org_id = org_id
        record.status = "scheduled"
        ingest_job_repository.update(record)
        schedule_ingest_job(job_id=record.job_id, run_at=run_at)
        return {"status": "scheduled", "job_id": record.job_id, "queue": True}
    enqueue_reserved_ingest_job(record, payload)
    return {"status": "queued", "job_id": record.job_id, "queue": True}


def dispatch_local_ingest_start(
    *,
    namespace: str,
    org_id: str,
    project_id: str,
    job: dict,
    lock: threading.Lock,
    payload: dict[str, Any],
    thread_target: Callable[..., None],
    thread_args: tuple,
    webhook_url: str | None,
    correlation_id: str | None,
    reserve_local_job: Callable[..., None],
) -> dict[str, Any]:
    reserve_local_job(namespace=namespace, org_id=org_id, job=job, lock=lock)
    with lock:
        job["webhook_url"] = (webhook_url or "").strip() or None
        job["job_payload"] = {
            "project_id": project_id,
            "org_id": org_id,
            "correlation_id": correlation_id,
        }
    result = dispatch_ingest(
        namespace=namespace,
        thread_target=thread_target,
        thread_args=thread_args,
        thread_name=f"ingest-{project_id}",
        queue_payload=payload,
    )
    with lock:
        if result.get("queue"):
            job.update(
                running=True,
                status="queued",
                logs=[],
                progress={"phase": "queued", "completed": 0, "total": 0},
                started_at=time.time(),
                finished_at=None,
            )
        else:
            job.update(status="running", progress={"phase": "init", "completed": 0, "total": 0})
    if not result.get("job_id"):
        result["job_id"] = f"inprocess:{namespace}"
    return result


def try_reserve_queue_namespace(*, namespace: str, org_id: str) -> Any:
    if not (os.getenv("REDIS_URL", "").strip()):
        return None
    record = try_reserve_ingest_namespace(namespace, org_id=org_id)
    if record is None:
        unregister_org_active_job(org_id, namespace)
        raise HTTPException(
            status_code=409,
            detail="Ingestion already running for this project.",
        )
    return record


def rollback_ingest_dispatch_reservation(
    *,
    reserved_queue: bool,
    reserved_local: bool,
    namespace: str,
    org_id: str,
    job: dict,
    lock: threading.Lock,
    release_local_job: Callable[..., None],
) -> None:
    if reserved_queue:
        release_ingest_reservation(namespace, org_id=org_id)
    if reserved_local:
        release_local_job(job=job, lock=lock)
        unregister_org_active_job(org_id, namespace)
