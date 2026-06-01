"""RQ-style ingest worker consuming Redis queue."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from api.ingest_hooks import resolve_ingest_success_hook
from api.ingest_runtime import merge_manifest_ingest_env, run_ingest_job
from api.jobs.ingest_queue import IngestJobRepository, ingest_job_repository, queue_enabled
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


# ── Job log capture ───────────────────────────────────────────────────────────

class _JobLogHandler(logging.Handler):
    """Routes rfp_system log records into job["logs"] during a pipeline run.

    Skips records emitted by _append_ingest_job_log — that function already
    writes directly to job["logs"], so capturing its log.info() call too
    would produce duplicate entries.
    """

    _SKIP_FUNCS = frozenset({"_append_ingest_job_log"})

    def __init__(self, job: dict, lock: threading.Lock) -> None:
        super().__init__(logging.INFO)
        self._job = job
        self._lock = lock

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.funcName in self._SKIP_FUNCS:
                return
            msg = record.getMessage().rstrip()
            if not msg:
                return
            with self._lock:
                self._job["logs"].append(msg)
        except Exception:
            pass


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
        record = repo.get(job_id)
        if record is not None:
            record.logs = current_logs
            repo.update(record)
    except Exception:
        pass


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


def _process_job(job_id: str, queue_key: str) -> None:
    if not embedding_server_ready_for_ingest():
        repo = ingest_job_repository
        record = repo.get(job_id)
        if record is not None:
            client = _redis_client()
            _requeue_job(client, queue_key, job_id, record, repo)
        return

    _health_state["status"] = "processing"
    _health_state["last_job_id"] = job_id

    repo = ingest_job_repository
    record = repo.get(job_id)
    if record is None:
        _health_state["status"] = "idle"
        return
    payload = record.payload
    record.status = "running"
    record.started_at = time.time()
    repo.update(record)
    job_dict = record.to_dict()
    lock = threading.Lock()

    # Flush logs to Redis every second so the UI sees live progress
    flush_stop = threading.Event()
    def _flush_loop() -> None:
        while not flush_stop.wait(1.0):
            _flush_logs_to_redis(job_id, job_dict, lock, repo)
    flush_thread = threading.Thread(target=_flush_loop, daemon=True, name=f"log-flush-{job_id[:8]}")
    flush_thread.start()

    def merge_env(env: dict) -> None:
        merge_manifest_ingest_env(env, payload.get("project_id"))

    hook = resolve_ingest_success_hook(
        payload.get("success_hook"),
        project_id=payload.get("project_id"),
    )
    # Attach a log handler so all rfp_system log lines appear live in the UI
    _log_handler = _JobLogHandler(job_dict, lock)
    logging.getLogger("rfp_system").addHandler(_log_handler)
    try:
        run_ingest_job(
            job=job_dict,
            lock=lock,
            staged_paths=list(payload.get("staged_paths") or []),
            clean_first=bool(payload.get("clean_first")),
            formats=payload.get("formats"),
            merge_env=merge_env,
            on_success=hook,
            project_id=payload.get("project_id"),
            phase=str(payload.get("phase") or "ingest"),
            sweep_removed_sources=bool(payload.get("sweep_removed_sources")),
        )
        record = repo.get(job_id) or record
        record.status = "done" if job_dict.get("status") == "done" else "error"
    except Exception as exc:
        record = repo.get(job_id) or record
        record.status = "error"
        record.logs.append(f"ERROR: {exc}")
        log.error("ingest worker job failed: %s", exc)
    finally:
        logging.getLogger("rfp_system").removeHandler(_log_handler)
        flush_stop.set()
        flush_thread.join(timeout=2)

    # Final write: copy all accumulated logs from job_dict into the record
    record.logs = list(job_dict.get("logs") or record.logs)
    record.finished_at = time.time()
    repo.update(record)
    _health_state["jobs_processed"] += 1
    _health_state["status"] = "idle"


def main() -> None:
    if not queue_enabled():
        log.warning("INGEST_QUEUE_ENABLED is false; worker exiting.")
        return
    _start_health_server()
    _health_state["status"] = "idle"
    client = _redis_client()
    log.info("Ingest worker started.")
    _wait_for_embedding_server()
    while True:
        queue_keys = sorted(client.smembers("ingest:queues") or ["ingest:queue:default"])
        if not queue_keys:
            queue_keys = ["ingest:queue:default"]
        try:
            item = client.brpop(queue_keys, timeout=5)
        except Exception:
            continue
        if not item:
            continue
        queue_key, raw = item
        data = json.loads(raw)
        _process_job(str(data["job_id"]), str(queue_key))


if __name__ == "__main__":
    main()
