"""Pause/resume checkpoints for ingest jobs."""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any

from local_rag.logger import log

INGEST_PAUSE_PREFIX = "ingest:pause:"
INGEST_CHECKPOINT_PREFIX = "ingest:checkpoint:"
_LOCAL_CHECKPOINTS_LOCK = threading.Lock()
_LOCAL_CHECKPOINTS: dict[str, dict[str, Any]] = {}


def _redis_client():
    from local_rag.db.redis_client import get_redis_client

    client = get_redis_client(default_url="redis://localhost:6379/0")
    if client is None:
        import redis

        url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
        return redis.from_url(url, decode_responses=True)
    return client


def _redis_available() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


def _pause_key(namespace: str, org_id: str | None = None) -> str:
    ns = (namespace or "").strip()
    oid = (org_id or "").strip()
    if oid:
        return f"{INGEST_PAUSE_PREFIX}{oid}:{ns}"
    return f"{INGEST_PAUSE_PREFIX}{ns}"


def _checkpoint_key(job_id: str) -> str:
    return f"{INGEST_CHECKPOINT_PREFIX}{(job_id or '').strip()}"


def request_ingest_pause(
    namespace: str,
    *,
    org_id: str | None = None,
) -> bool:
    ns = (namespace or "").strip()
    if not ns:
        return False
    from api.ingest_dispatch import ingest_job_is_running
    from api.ingest_jobs import job_store

    job, lock = job_store.namespace(ns)
    if not ingest_job_is_running(ns, job, lock, org_id=org_id):
        return False
    local_paused = job_store.request_pause(ns, org_id=org_id)
    if _redis_available():
        client = _redis_client()
        client.set(_pause_key(ns, org_id), "1", ex=86400)
        log.info("Ingest pause requested (redis propagated) ns=%s org=%s", ns, org_id)
        return True
    if not local_paused:
        return False
    log.info("Ingest pause requested ns=%s org=%s", ns, org_id)
    return True


def clear_ingest_pause(namespace: str, *, org_id: str | None = None) -> None:
    ns = (namespace or "").strip()
    if not ns:
        return
    from api.ingest_jobs import job_store

    job_store.clear_pause(ns, org_id=org_id)
    if _redis_available():
        client = _redis_client()
        client.delete(_pause_key(ns, org_id))


def is_ingest_pause_requested(namespace: str, *, org_id: str | None = None) -> bool:
    ns = (namespace or "").strip()
    if not ns:
        return False
    from api.ingest_jobs import job_store

    if job_store.is_pause_requested(ns, org_id=org_id):
        return True
    if not _redis_available():
        return False
    client = _redis_client()
    return bool(client.exists(_pause_key(ns, org_id)))


def save_ingest_checkpoint(
    job_id: str,
    *,
    namespace: str,
    org_id: str | None,
    project_id: str | None,
    completed_paths: list[str],
    remaining_paths: list[str],
    payload: dict[str, Any],
) -> None:
    jid = (job_id or "").strip()
    if not jid:
        return
    body = {
        "job_id": jid,
        "namespace": namespace,
        "org_id": org_id,
        "project_id": project_id,
        "completed_paths": completed_paths,
        "remaining_paths": remaining_paths,
        "payload": payload,
        "saved_at": time.time(),
    }
    if _redis_available():
        client = _redis_client()
        client.set(_checkpoint_key(jid), json.dumps(body), ex=7 * 86400)
        return
    log.warning(
        "REDIS_URL is unset; storing ingest checkpoint in-process only (not durable across restarts) job_id=%s",
        jid,
    )
    with _LOCAL_CHECKPOINTS_LOCK:
        _LOCAL_CHECKPOINTS[jid] = body


def load_ingest_checkpoint(job_id: str) -> dict[str, Any] | None:
    jid = (job_id or "").strip()
    if not jid:
        return None
    if not _redis_available():
        with _LOCAL_CHECKPOINTS_LOCK:
            data = _LOCAL_CHECKPOINTS.get(jid)
            return dict(data) if isinstance(data, dict) else None
    client = _redis_client()
    raw = client.get(_checkpoint_key(jid))
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def clear_ingest_checkpoint(job_id: str) -> None:
    jid = (job_id or "").strip()
    if not jid:
        return
    if not _redis_available():
        with _LOCAL_CHECKPOINTS_LOCK:
            _LOCAL_CHECKPOINTS.pop(jid, None)
        return
    client = _redis_client()
    client.delete(_checkpoint_key(jid))
