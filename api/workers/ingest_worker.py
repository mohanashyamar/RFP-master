"""RQ-style ingest worker consuming Redis queue."""

from __future__ import annotations

import json
import os
import time

from api.ingest_hooks import resolve_ingest_success_hook
from api.ingest_runtime import merge_product_ingest_env, run_ingest_job
from api.jobs.ingest_queue import IngestJobRepository, ingest_job_repository, queue_enabled
from local_rag.logger import log


def _redis_client():
    import redis

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    return redis.from_url(url, decode_responses=True)


def _process_job(job_id: str) -> None:
    repo = ingest_job_repository
    record = repo.get(job_id)
    if record is None:
        return
    payload = record.payload
    record.status = "running"
    record.started_at = time.time()
    repo.update(record)
    job_dict = record.to_dict()
    lock = __import__("threading").Lock()

    def merge_env(env: dict) -> None:
        merge_product_ingest_env(env, payload.get("project_id"))

    hook = resolve_ingest_success_hook(
        payload.get("success_hook"),
        project_id=payload.get("project_id"),
    )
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
    record.finished_at = time.time()
    repo.update(record)


def main() -> None:
    if not queue_enabled():
        log.warning("INGEST_QUEUE_ENABLED is false; worker exiting.")
        return
    client = _redis_client()
    log.info("Ingest worker started.")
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
        _, raw = item
        data = json.loads(raw)
        _process_job(str(data["job_id"]))


if __name__ == "__main__":
    main()
