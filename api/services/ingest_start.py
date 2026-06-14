"""Ingest start guards: staged limits, rate limit, org concurrency, atomic reserve."""

from __future__ import annotations

import hashlib
import os
import threading
import time
from pathlib import Path
from typing import Callable

from fastapi import HTTPException

from api.ingest_dispatch import dispatch_ingest, ingest_job_is_running
from api.jobs.ingest_queue import (
    IdempotencyScopeError,
    clear_ingest_idempotency,
    get_ingest_idempotency_job_id,
    ingest_job_repository,
    queue_enabled,
    release_ingest_reservation,
    set_ingest_idempotency,
    try_acquire_org_concurrency,
    try_reserve_ingest_namespace,
    unregister_org_active_job,
)
from api.services.ingest_quotas import check_org_ingest_start_throughput
from local_rag.logger import log
from local_rag.security.rate_limit.policy import RateLimitPolicyKind
from local_rag.security.rate_limit.service import check_rate_limit

_DEFAULT_MAX_FILES = 5000
_DEFAULT_MAX_STAGED_BYTES = 5 * 1024 * 1024 * 1024
_DEFAULT_ORG_CONCURRENCY = 2
_DEFAULT_START_RATE_PER_MINUTE = 10
_IDEMPOTENCY_TTL_SECONDS = 86400


def ingest_max_files_per_start(org_id: str | None = None) -> int:
    if org_id is not None or _postgres_ingest_config_enabled():
        from local_rag.db.org_ingest_config_resolve import resolve_ingest_max_files_per_start

        return resolve_ingest_max_files_per_start(org_id)
    raw = os.getenv("INGEST_MAX_FILES_PER_START", str(_DEFAULT_MAX_FILES)).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return _DEFAULT_MAX_FILES


def ingest_max_staged_bytes(org_id: str | None = None) -> int:
    if org_id is not None or _postgres_ingest_config_enabled():
        from local_rag.db.org_ingest_config_resolve import resolve_ingest_max_staged_bytes

        return resolve_ingest_max_staged_bytes(org_id)
    raw = os.getenv("INGEST_MAX_STAGED_BYTES", str(_DEFAULT_MAX_STAGED_BYTES)).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return _DEFAULT_MAX_STAGED_BYTES


def ingest_max_concurrent_per_org(org_id: str | None = None) -> int:
    if org_id is not None or _postgres_ingest_config_enabled():
        from local_rag.db.org_ingest_config_resolve import resolve_ingest_max_concurrent_per_org

        return resolve_ingest_max_concurrent_per_org(org_id)
    raw = os.getenv("INGEST_MAX_CONCURRENT_PER_ORG", str(_DEFAULT_ORG_CONCURRENCY)).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return _DEFAULT_ORG_CONCURRENCY


def _postgres_ingest_config_enabled() -> bool:
    try:
        from local_rag.db.postgres import is_postgres_store_enabled

        return is_postgres_store_enabled()
    except Exception:
        return False


def collect_staged_paths(uploads: Path, supported_extensions: set[str]) -> list[str]:
    return [
        str(path)
        for path in sorted(uploads.rglob("*"))
        if path.is_file() and path.suffix.lower() in supported_extensions
    ]


def enforce_staged_start_limits(staged_paths: list[str], *, org_id: str | None = None) -> int:
    """Return total staged bytes; raise HTTP 400 when limits exceeded."""
    max_files = ingest_max_files_per_start(org_id)
    if len(staged_paths) > max_files:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Too many staged files ({len(staged_paths)}). "
                f"Maximum per ingest start is {max_files}."
            ),
        )
    total_bytes = 0
    for raw in staged_paths:
        try:
            total_bytes += Path(raw).stat().st_size
        except OSError:
            continue
    max_bytes = ingest_max_staged_bytes(org_id)
    if total_bytes > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Staged payload too large ({total_bytes} bytes). "
                f"Maximum per ingest start is {max_bytes} bytes."
            ),
        )
    return total_bytes


def check_ingest_start_rate_limit(*, org_id: str, project_id: str) -> None:
    result = check_rate_limit(
        kind=RateLimitPolicyKind.INGEST_START,
        bucket_key=f"{org_id}:{project_id}",
        org_id=org_id,
    )
    if result.limited:
        raise HTTPException(
            status_code=429,
            detail="Ingest start rate limit exceeded. Try again later.",
        )


def _ensure_org_concurrency(*, org_id: str, namespace: str) -> None:
    limit = ingest_max_concurrent_per_org(org_id)
    if not try_acquire_org_concurrency(org_id, namespace, limit):
        raise HTTPException(
            status_code=429,
            detail=(
                f"Organization {org_id!r} has reached the concurrent ingest limit "
                f"({limit})."
            ),
        )


def _normalize_idempotency_key(raw: str | None) -> str | None:
    value = (raw or "").strip()
    return value or None


def _idempotency_storage_key(*, org_id: str, project_id: str, idempotency_key: str) -> str:
    digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:32]
    return f"{org_id}:{project_id}:{digest}"


def resolve_idempotent_start(
    *,
    org_id: str,
    project_id: str,
    idempotency_key: str | None,
) -> dict | None:
    """Return a prior start response when the idempotency key was already accepted."""
    key = _normalize_idempotency_key(idempotency_key)
    if key is None:
        return None
    storage_key = _idempotency_storage_key(
        org_id=org_id,
        project_id=project_id,
        idempotency_key=key,
    )
    prior_job_id = get_ingest_idempotency_job_id(storage_key)
    if not prior_job_id:
        return None
    from api.jobs.ingest_queue import lookup_ingest_job_snapshot

    live = lookup_ingest_job_snapshot(prior_job_id) or {}
    return {
        "status": live.get("status") or "started",
        "project_id": project_id,
        "file_count": 0,
        "inprocess": not queue_enabled(),
        "job_id": prior_job_id,
        "idempotent": True,
        "sweep_removed_sources": False,
        "running": bool(live.get("running")),
        "progress": live.get("progress"),
        "last_error": live.get("last_error"),
    }


def _reserve_local_job(
    *,
    namespace: str,
    org_id: str,
    job: dict,
    lock: threading.Lock,
) -> None:
    with lock:
        if ingest_job_is_running(namespace, job, lock, org_id=org_id):
            raise HTTPException(
                status_code=409,
                detail="Ingestion already running for this project.",
            )
        job.update(
            running=True,
            status="starting",
            logs=[],
            progress={"phase": "starting", "completed": 0, "total": 0},
            started_at=time.time(),
            finished_at=None,
        )


def _release_local_job(*, job: dict, lock: threading.Lock) -> None:
    with lock:
        job.update(
            running=False,
            status="idle",
            logs=[],
            progress=None,
            started_at=None,
            finished_at=None,
        )


def dispatch_project_ingest_start(
    *,
    project_id: str,
    org_id: str,
    namespace: str,
    job: dict,
    lock: threading.Lock,
    staged_paths: list[str],
    clean_first: bool,
    formats: list[str] | None,
    sweep_removed_sources: bool,
    thread_target: Callable[..., None],
    thread_args: tuple,
    idempotency_key: str | None,
    success_hook: str,
    correlation_id: str | None = None,
    webhook_url: str | None = None,
    run_after_utc: str | None = None,
    priority: str | None = "standard",
) -> dict:
    """Apply concurrency, reservation, and dispatch; roll back on failure."""
    check_ingest_start_rate_limit(org_id=org_id, project_id=project_id)
    check_org_ingest_start_throughput(org_id=org_id)
    _ensure_org_concurrency(org_id=org_id, namespace=namespace)
    reserved_queue = False
    reserved_local = False
    try:
        if queue_enabled() and os.getenv("REDIS_URL", "").strip():
            record = try_reserve_ingest_namespace(namespace, org_id=org_id)
            if record is None:
                unregister_org_active_job(org_id, namespace)
                raise HTTPException(
                    status_code=409,
                    detail="Ingestion already running for this project.",
                )
            reserved_queue = True
            queue_payload = {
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
            from api.jobs.ingest_scheduler import parse_run_after_utc, schedule_ingest_job

            run_at = parse_run_after_utc(run_after_utc)
            if run_at is not None and run_at > time.time() + 1.0:
                record.payload = queue_payload
                record.project_id = project_id
                record.org_id = org_id
                record.status = "scheduled"
                ingest_job_repository.update(record)
                schedule_ingest_job(job_id=record.job_id, run_at=run_at)
                result = {"status": "scheduled", "job_id": record.job_id, "queue": True}
            else:
                from api.jobs.ingest_queue import enqueue_reserved_ingest_job

                enqueue_reserved_ingest_job(record, queue_payload)
                result = {"status": "queued", "job_id": record.job_id, "queue": True}
        else:
            local_queue_payload = {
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
            _reserve_local_job(namespace=namespace, org_id=org_id, job=job, lock=lock)
            reserved_local = True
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
                queue_payload=local_queue_payload,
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
        storage_key = None
        normalized_key = _normalize_idempotency_key(idempotency_key)
        if normalized_key and result.get("job_id"):
            storage_key = _idempotency_storage_key(
                org_id=org_id,
                project_id=project_id,
                idempotency_key=normalized_key,
            )
            set_ingest_idempotency(storage_key, str(result["job_id"]), ttl_seconds=_IDEMPOTENCY_TTL_SECONDS)
        log.info(
            "Project ingest dispatched: project=%s org=%s files=%d queue=%s job_id=%s",
            project_id,
            org_id,
            len(staged_paths),
            bool(result.get("queue")),
            result.get("job_id"),
        )
        return result
    except IdempotencyScopeError as exc:
        if reserved_queue:
            release_ingest_reservation(namespace, org_id=org_id)
        if reserved_local:
            _release_local_job(job=job, lock=lock)
            unregister_org_active_job(org_id, namespace)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        if reserved_queue:
            release_ingest_reservation(namespace, org_id=org_id)
        if reserved_local:
            _release_local_job(job=job, lock=lock)
            unregister_org_active_job(org_id, namespace)
        raise
    except Exception:
        if reserved_queue:
            release_ingest_reservation(namespace, org_id=org_id)
        if reserved_local:
            _release_local_job(job=job, lock=lock)
            unregister_org_active_job(org_id, namespace)
        if idempotency_key:
            clear_ingest_idempotency(
                _idempotency_storage_key(
                    org_id=org_id,
                    project_id=project_id,
                    idempotency_key=idempotency_key,
                ),
            )
        raise
