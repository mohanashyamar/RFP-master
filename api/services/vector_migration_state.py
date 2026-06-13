"""Migration progress state — Redis with in-process fallback."""

from __future__ import annotations

import asyncio
import json
import os
import threading
from dataclasses import asdict, dataclass, field
from typing import Any

from local_rag.logger import log

_PROGRESS_PREFIX = "migration:"
_progress_lock = threading.Lock()
_progress_store: dict[str, dict[str, Any]] = {}
_progress_queues: dict[str, asyncio.Queue[dict[str, Any]]] = {}


def _redis_ttl() -> int:
    raw = os.getenv("MIGRATION_REDIS_TTL", "86400").strip()
    try:
        return max(60, int(raw))
    except ValueError:
        return 86400


def _redis_client():
    from local_rag.db.redis_client import get_redis_client

    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    return get_redis_client()


async def _async_redis_client():
    from local_rag.db.redis_client import get_async_redis_client

    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    return await get_async_redis_client()


def _redis_available() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


def _progress_key(job_id: str) -> str:
    return f"{_PROGRESS_PREFIX}{(job_id or '').strip()}:progress"


@dataclass
class MigrationProgress:
    job_id: str
    org_id: str
    source_backend: str
    target_backend: str
    collection_name: str
    total_chunks: int = 0
    processed_chunks: int = 0
    status: str = "PENDING"
    error: str | None = None
    started_at: float = 0.0
    finished_at: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def percentage(self) -> float:
        if self.total_chunks <= 0:
            return 0.0
        return round((self.processed_chunks / self.total_chunks) * 100.0, 1)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "org_id": self.org_id,
            "source_backend": self.source_backend,
            "target_backend": self.target_backend,
            "collection_name": self.collection_name,
            "processed_chunks": self.processed_chunks,
            "total_chunks": self.total_chunks,
            "percentage": self.percentage,
            "status": self.status,
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


def _store_progress_local(progress: MigrationProgress) -> dict[str, Any]:
    payload = progress.to_public_dict()
    job_id = progress.job_id
    with _progress_lock:
        _progress_store[job_id] = payload
        queue = _progress_queues.get(job_id)
    if queue is not None:
        try:
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            log.warning("[vector_migration_state] progress queue full job_id=%s", job_id)
    return payload


def put_progress(progress: MigrationProgress) -> None:
    payload = _store_progress_local(progress)
    if _redis_available():
        client = _redis_client()
        if client is not None:
            client.set(_progress_key(progress.job_id), json.dumps(payload), ex=_redis_ttl())


async def put_progress_async(progress: MigrationProgress) -> None:
    payload = _store_progress_local(progress)
    if not _redis_available():
        return
    client = await _async_redis_client()
    if client is None:
        return
    await client.set(_progress_key(progress.job_id), json.dumps(payload), ex=_redis_ttl())


def get_progress(job_id: str) -> dict[str, Any] | None:
    jid = (job_id or "").strip()
    if not jid:
        return None
    if _redis_available():
        client = _redis_client()
        raw = client.get(_progress_key(jid))
        if raw:
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                log.warning("[vector_migration_state] invalid redis payload job_id=%s", jid)
    with _progress_lock:
        return dict(_progress_store[jid]) if jid in _progress_store else None


async def get_progress_async(job_id: str) -> dict[str, Any] | None:
    jid = (job_id or "").strip()
    if not jid:
        return None
    if _redis_available():
        client = await _async_redis_client()
        if client is not None:
            raw = await client.get(_progress_key(jid))
            if raw:
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    log.warning("[vector_migration_state] invalid redis payload job_id=%s", jid)
    with _progress_lock:
        return dict(_progress_store[jid]) if jid in _progress_store else None


def subscribe_progress(job_id: str) -> asyncio.Queue[dict[str, Any]]:
    jid = (job_id or "").strip()
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
    with _progress_lock:
        _progress_queues[jid] = queue
        cached = _progress_store.get(jid)
    if cached:
        queue.put_nowait(dict(cached))
    return queue


def clear_subscription(job_id: str) -> None:
    jid = (job_id or "").strip()
    with _progress_lock:
        _progress_queues.pop(jid, None)
