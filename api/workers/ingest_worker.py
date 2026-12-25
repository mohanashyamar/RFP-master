"""RQ-style ingest worker consuming Redis queue."""

from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from pathlib import Path

from api.migration_boot import migrate_before_import

migrate_before_import(Path(__file__).resolve().parents[2])

from api.ingest_hooks import resolve_ingest_success_hook
from api.ingest_runtime import IngestJobRequest, merge_manifest_ingest_env, run_ingest_job
from api.jobs.ingest_queue import (
    IngestJobRepository,
    clear_ingest_heartbeat,
    clear_ingest_cancel_requested,
    finalize_ingest_reservation,
    handle_ingest_job_failure,
    ingest_job_repository,
    ingest_job_timeout_seconds,
    ingest_max_attempts,
    is_ingest_cancel_requested,
    move_job_to_dlq,
    queue_enabled,
    reconcile_stale_running_jobs,
    resolve_ingest_queue_keys,
    touch_ingest_heartbeat,
)
from local_rag.health import embedding_server_ready_for_ingest
from local_rag.logger import log

_EMBED_WAIT_LOG = "Waiting for embedding model server to become ready…"
_EMBED_WAIT_SECONDS = 5

# ── Health server ─────────────────────────────────────────────────────────────

_health_state: dict = {"status": "starting", "jobs_processed": 0, "last_job_id": None}


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/health":
            body = json.dumps(_health_state).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *_args) -> None:
        pass  # suppress per-request access logs


def _start_health_server(port: int = 8001) -> None:
    server = HTTPServer(("0.0.0.0", port), _HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True, name="worker-health").start()
    log.info("Ingest worker health server listening on :%d", port)


# ── Redis client ──────────────────────────────────────────────────────────────

def _redis_client():
    import redis

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    return redis.from_url(url, decode_responses=True)


def _flush_logs_to_redis(
    job_id: str,
    job_dict: dict,
    lock: threading.Lock,
    repo: IngestJobRepository,
) -> None:
    """Copy current in-memory job logs to Redis so the UI can see live progress."""
    try:
        with lock:
            current_logs = list(job_dict.get("logs") or [])
            current_progress = job_dict.get("progress")
            current_status = job_dict.get("status")
        record = repo.get(job_id)
        if record is not None:
            record.logs = current_logs
            if current_progress is not None:
                record.progress = current_progress
            if current_status:
                record.status = str(current_status)
            repo.update(record)
    except Exception as exc:
        log.warning(
            "Failed to flush ingest job logs to Redis job_id=%s error=%s",
            job_id,
            exc,
            exc_info=True,
        )


def _wait_for_embedding_server() -> None:
    while not embedding_server_ready_for_ingest():
        log.info(_EMBED_WAIT_LOG)
        time.sleep(_EMBED_WAIT_SECONDS)


def _requeue_job(client, queue_key: str, job_id: str, record, repo: IngestJobRepository) -> None:
    record.status = "queued"
    if _EMBED_WAIT_LOG not in record.logs:
        record.logs.append(_EMBED_WAIT_LOG)
    repo.update(record)
    client.lpush(
        queue_key,
        json.dumps({"job_id": job_id, "namespace": record.namespace}),
    )
    time.sleep(_EMBED_WAIT_SECONDS)


def _failure_message(logs: list[str]) -> str:
    for line in reversed(logs):
        if line.startswith("ERROR:"):
            return line
    return logs[-1] if logs else "ingest pipeline failed"


def _requeue_when_embedding_unavailable(job_id: str, queue_key: str) -> bool:
    """Re-queue the job when the embedding server is down; return True to stop processing."""
    if embedding_server_ready_for_ingest():
        return False
    repo = ingest_job_repository
    record = repo.get(job_id)
    if record is not None:
        client = _redis_client()
        _requeue_job(client, queue_key, job_id, record, repo)
    return True


def _requeue_when_wrong_tenant(
    job_id: str,
    queue_key: str,
    record,
    tenant_org: str,
) -> bool:
    """Re-queue cross-tenant jobs; return True when this worker should not run the job."""
    if not (tenant_org and record.org_id and record.org_id != tenant_org):
        return False
    record.attempts += 1
    error = (
        f"No tenant worker for org_id={record.org_id!r} "
        f"(worker TENANT_NAMESPACE={tenant_org!r})"
    )
    record.last_error = error
    repo = ingest_job_repository
    if record.attempts >= ingest_max_attempts():
        move_job_to_dlq(record, error=error)
        log.error(
            "ingest job %s orphaned across tenants after %s attempts: %s",
            job_id,
            record.attempts,
            error,
        )
        return True
    repo.update(record)
    client = _redis_client()
    client.lpush(
        queue_key,
        json.dumps({"job_id": job_id, "namespace": record.namespace}),
    )
    return True


def _set_worker_health(status: str) -> None:
    _health_state["status"] = status


def _cancel_job_before_run(record, repo, job_id: str) -> bool:
    if not is_ingest_cancel_requested(record.namespace, org_id=record.org_id):
        return False
    record.status = "cancelled"
    record.finished_at = time.time()
    repo.update(record)
    finalize_ingest_reservation(record.namespace, org_id=record.org_id)
    log.info(
        "Ingest job cancelled (pre-run) job_id=%s ns=%s org=%s",
        job_id,
        record.namespace,
        record.org_id,
    )
    return True


def _start_job_background_threads(
    job_id: str,
    record,
    job_dict: dict,
    lock: threading.Lock,
    repo: IngestJobRepository,
    cancel_token,
) -> tuple[threading.Event, threading.Thread, threading.Event, threading.Thread]:
    flush_stop = threading.Event()

    def _flush_loop() -> None:
        from api.jobs.ingest_checkpoints import is_ingest_pause_requested

        while not flush_stop.wait(1.0):
            if is_ingest_cancel_requested(record.namespace, org_id=record.org_id):
                cancel_token.request_cancel()
            elif is_ingest_pause_requested(record.namespace, org_id=record.org_id):
                cancel_token.request_pause()
            touch_ingest_heartbeat(job_id)
            _flush_logs_to_redis(job_id, job_dict, lock, repo)

    flush_thread = threading.Thread(
        target=_flush_loop,
        daemon=True,
        name=f"log-flush-{job_id[:8]}",
    )
    flush_thread.start()
    watchdog_stop = threading.Event()

    def _job_watchdog() -> None:
        deadline = time.time() + ingest_job_timeout_seconds()
        while not watchdog_stop.wait(5.0):
            if time.time() >= deadline:
                cancel_token.request_cancel()
                log.warning(
                    "Ingest job watchdog fired cancel job_id=%s ns=%s timeout_s=%.0f",
                    job_id,
                    record.namespace,
                    ingest_job_timeout_seconds(),
                )
                return

    watchdog_thread = threading.Thread(
        target=_job_watchdog,
        daemon=True,
        name=f"ingest-watchdog-{job_id[:8]}",
    )
    watchdog_thread.start()
    return flush_stop, flush_thread, watchdog_stop, watchdog_thread


def _build_ingest_job_request(
    *,
    job_dict: dict,
    lock: threading.Lock,
    payload: dict,
    record,
    cancel_token,
    trace_id: str,
    hook,
) -> IngestJobRequest:
    return IngestJobRequest(
        job=job_dict,
        lock=lock,
        staged_paths=list(payload.get("staged_paths") or []),
        clean_first=bool(payload.get("clean_first")),
        formats=payload.get("formats"),
        merge_env=lambda env: merge_manifest_ingest_env(env, payload.get("project_id")),
        on_success=hook,
        project_id=payload.get("project_id"),
        phase=str(payload.get("phase") or "ingest"),
        sweep_removed_sources=bool(payload.get("sweep_removed_sources")),
        org_id=record.org_id,
        cancel_token=cancel_token,
        trace_id=trace_id,
        job_namespace=record.namespace,
        job_payload=dict(payload),
        webhook_url=str(payload.get("webhook_url") or "").strip() or None,
    )


def _finalize_running_job_record(record, repo, job_id: str, job_dict: dict, queue_key: str) -> None:
    record = repo.get(job_id) or record
    record.logs = list(job_dict.get("logs") or record.logs)
    terminal_status = str(job_dict.get("status") or "")
    if terminal_status in {"done", "partial", "cancelled", "paused"}:
        record.status = terminal_status
        record.finished_at = time.time()
        repo.update(record)
        log.info(
            "Ingest job finished job_id=%s ns=%s org=%s status=%s",
            job_id,
            record.namespace,
            record.org_id,
            terminal_status,
        )
        return
    handle_ingest_job_failure(
        record,
        error=_failure_message(record.logs),
        queue_key=queue_key,
    )


def _process_job(job_id: str, queue_key: str) -> None:
    if _requeue_when_embedding_unavailable(job_id, queue_key):
        return

    _set_worker_health("processing")
    _health_state["last_job_id"] = job_id

    repo = ingest_job_repository
    record = repo.get(job_id)
    if record is None:
        _set_worker_health("idle")
        return
    if _cancel_job_before_run(record, repo, job_id):
        _set_worker_health("idle")
        return
    tenant_org = os.getenv("TENANT_NAMESPACE", "").strip()
    if _requeue_when_wrong_tenant(job_id, queue_key, record, tenant_org):
        _set_worker_health("idle")
        return
    payload = record.payload
    record.status = "running"
    record.started_at = time.time()
    repo.update(record)
    log.info(
        "Ingest job running job_id=%s ns=%s org=%s project=%s",
        job_id,
        record.namespace,
        record.org_id,
        payload.get("project_id"),
    )
    job_dict = record.to_dict()
    job_dict["job_id"] = job_id
    lock = threading.Lock()

    from api.ingest_jobs import job_store

    cancel_token = job_store.cancel_token_for(record.namespace)
    flush_stop, flush_thread, watchdog_stop, _watchdog_thread = _start_job_background_threads(
        job_id,
        record,
        job_dict,
        lock,
        repo,
        cancel_token,
    )
    hook = resolve_ingest_success_hook(
        payload.get("success_hook"),
        project_id=payload.get("project_id"),
        org_id=record.org_id,
    )
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    org_token = set_active_org_id(record.org_id) if record.org_id else None
    if record.org_id:
        from local_rag.runtime.bootstrap import load_org_dotenv

        load_org_dotenv(record.org_id)
    trace_id = str(payload.get("correlation_id") or "").strip() or job_id
    touch_ingest_heartbeat(job_id)
    try:
        run_ingest_job(
            _build_ingest_job_request(
                job_dict=job_dict,
                lock=lock,
                payload=payload,
                record=record,
                cancel_token=cancel_token,
                trace_id=trace_id,
                hook=hook,
            ),
        )
        _finalize_running_job_record(record, repo, job_id, job_dict, queue_key)
    except Exception as exc:
        record = repo.get(job_id) or record
        record.logs.append(f"ERROR: {exc}")
        log.error("ingest worker job failed: %s", exc)
        handle_ingest_job_failure(record, error=str(exc), queue_key=queue_key)
    finally:
        watchdog_stop.set()
        clear_ingest_heartbeat(job_id)
        if org_token is not None:
            reset_active_org_id(org_token)
        flush_stop.set()
        flush_thread.join(timeout=2)
        record = repo.get(job_id) or record
        if record.status in {"done", "partial", "cancelled", "paused", "error"}:
            finalize_ingest_reservation(record.namespace, org_id=record.org_id)
            clear_ingest_cancel_requested(record.namespace, org_id=record.org_id)

    _health_state["jobs_processed"] += 1
    _set_worker_health("idle")


def _run_idle_queue_maintenance(tenant_org: str) -> None:
    from api.jobs.ingest_scheduler import promote_due_scheduled_jobs
    from api.jobs.ingest_webhooks import process_webhook_retries

    promote_due_scheduled_jobs(tenant_org=tenant_org or None)
    process_webhook_retries(limit=10)


def _parse_queue_job_id(raw: str) -> str | None:
    try:
        data = json.loads(raw)
        job_id = data.get("job_id")
        if not job_id:
            raise KeyError("job_id")
        return str(job_id)
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        log.error("Ingest worker received malformed queue entry — skipping: %s", exc)
        return None


def main() -> None:
    from local_rag.ingest.limits_env import enforce_ingest_limit_configuration, log_ingest_limit_warnings
    from local_rag.runtime.project_store_policy import validate_cloud_project_store

    from local_rag.runtime.model_download_guard import enforce_model_download_policy

    enforce_model_download_policy()
    enforce_ingest_limit_configuration()
    log_ingest_limit_warnings()
    validate_cloud_project_store()
    from local_rag.db.alembic_runner import run_alembic_upgrade, run_pgvector_alembic_upgrade

    run_alembic_upgrade()
    run_pgvector_alembic_upgrade()
    if not queue_enabled():
        log.warning("INGEST_QUEUE_ENABLED is false; worker exiting.")
        return
    _start_health_server()
    _health_state["status"] = "idle"
    client = _redis_client()
    log.info("Ingest worker started.")
    tenant_org = os.getenv("TENANT_NAMESPACE", "").strip()
    if tenant_org:
        log.info("Tenant-scoped ingest worker org=%s", tenant_org)
    _wait_for_embedding_server()
    reconcile_stale_running_jobs(tenant_org=tenant_org or None)
    _consecutive_redis_errors = 0
    while True:
        queue_keys = resolve_ingest_queue_keys(client)
        try:
            item = client.brpop(queue_keys, timeout=5)
            _consecutive_redis_errors = 0
        except Exception as _brpop_exc:
            _consecutive_redis_errors += 1
            if _consecutive_redis_errors == 1 or _consecutive_redis_errors % 12 == 0:
                log.error(
                    "Ingest worker Redis read failed (consecutive=%d): %s",
                    _consecutive_redis_errors, _brpop_exc,
                )
            continue
        if not item:
            _run_idle_queue_maintenance(tenant_org)
            continue
        queue_key, raw = item
        job_id = _parse_queue_job_id(raw)
        if job_id is None:
            continue
        _process_job(job_id, str(queue_key))


if __name__ == "__main__":
    main()
