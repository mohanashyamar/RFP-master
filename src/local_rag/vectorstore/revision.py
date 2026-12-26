"""KB disk revision marker — cross-process ingest/cache invalidation."""

from __future__ import annotations

import os
import threading
import time
from typing import Any

from local_rag import config
from local_rag.logger import log

KB_REVISION_MARKER = ".kb_epoch"
_MAX_TRACKED_REVISIONS = 512
_last_synced_kb_revision: str = ""
_last_synced_kb_revisions: dict[tuple[str, str, str], str] = {}
_revision_lock = threading.RLock()
_redis_clients: dict[str, Any] = {}
_redis_lock = threading.Lock()


def _get_pooled_redis_client(url: str) -> Any | None:
    if not url:
        return None
    with _redis_lock:
        client = _redis_clients.get(url)
        if client is not None:
            return client
        import redis

        pool = redis.ConnectionPool.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
            max_connections=16,
        )
        client = redis.Redis(connection_pool=pool)
        _redis_clients[url] = client
        return client


def _revision_scope_key() -> tuple[str, str, str]:
    db_path = str(config.active_vector_db_path())
    try:
        from local_rag.org.context import get_active_org_id
        from local_rag.runtime_config.access import active_rag_config

        oid = (get_active_org_id() or "").strip()
        coll = active_rag_config().active_collection_name()
        return (oid, db_path, coll)
    except Exception:
        return ("", db_path, "")


def read_kb_revision_marker() -> str:
    path = config.active_vector_db_path() / KB_REVISION_MARKER
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _redis_epoch_key() -> str:
    oid, db_path, coll = _revision_scope_key()
    if coll:
        return f"kb:epoch:{oid}:{coll}" if oid else f"kb:epoch:{coll}"
    return f"kb:epoch:{db_path}"


def read_effective_kb_epoch() -> str:
    """Read KB revision epoch from Redis when configured, falling back to local .kb_epoch."""
    url = os.getenv("REDIS_URL", "").strip()
    if url:
        try:
            client = _get_pooled_redis_client(url)
            val = client.get(_redis_epoch_key()) if client is not None else None
            if val:
                return str(val).strip()
        except Exception:
            pass
    return read_kb_revision_marker()


def bump_kb_revision_marker() -> None:
    """Notify all processes that the KB changed (local .kb_epoch + optional Redis epoch)."""
    epoch = str(time.time_ns())
    path = config.active_vector_db_path() / KB_REVISION_MARKER
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{KB_REVISION_MARKER}.{os.getpid()}.tmp")
    try:
        tmp.write_text(epoch, encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    url = os.getenv("REDIS_URL", "").strip()
    if url:
        try:
            client = _get_pooled_redis_client(url)
            if client is not None:
                client.set(_redis_epoch_key(), epoch)
        except Exception:
            pass


def mark_kb_revision_synced() -> None:
    key = _revision_scope_key()
    epoch = read_effective_kb_epoch()
    with _revision_lock:
        if key not in _last_synced_kb_revisions and len(_last_synced_kb_revisions) >= _MAX_TRACKED_REVISIONS:
            oldest = next(iter(_last_synced_kb_revisions))
            _last_synced_kb_revisions.pop(oldest, None)
        _last_synced_kb_revisions[key] = epoch


def last_synced_kb_revision() -> str:
    key = _revision_scope_key()
    with _revision_lock:
        return _last_synced_kb_revisions.get(key, "")


def set_last_synced_kb_revision(value: str) -> None:
    key = _revision_scope_key()
    with _revision_lock:
        if key not in _last_synced_kb_revisions and len(_last_synced_kb_revisions) >= _MAX_TRACKED_REVISIONS:
            oldest = next(iter(_last_synced_kb_revisions))
            _last_synced_kb_revisions.pop(oldest, None)
        _last_synced_kb_revisions[key] = value


def _active_index_config() -> dict | None:
    try:
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
        if manifest is not None and hasattr(manifest, "index"):
            index = getattr(manifest, "index", None)
            if isinstance(index, dict):
                return index
    except Exception:
        pass
    return None


def _reload_non_chroma_bindings() -> bool:
    from local_rag.index.bm25_sidecar import get_bm25_sidecar
    from local_rag.retrieval.search_orchestrator import SearchOrchestrator

    get_bm25_sidecar().reload_payload()
    SearchOrchestrator().reload_providers()
    mark_kb_revision_synced()
    return True


def sync_vectorstore_if_kb_rebuilt_externally() -> bool:
    """
    If another process updated the index on disk or Redis, reload stale in-process handles.

    Safe to call often; returns immediately when the revision marker is unchanged.
    """
    current = read_effective_kb_epoch()
    previous = last_synced_kb_revision()
    if current == previous:
        return True
    log.info(
        f"[vectorstore] KB revision changed ({previous!r} -> {current!r}); "
        "rebinding index providers."
    )
    from local_rag.index.registry import resolve_backend_name
    from local_rag.retrieval.search_orchestrator import SearchOrchestrator

    backend = resolve_backend_name(_active_index_config())
    SearchOrchestrator().reload_providers()
    if backend == "chroma":
        from local_rag.vectorstore.cache import get_db

        loaded = get_db().load(force=True)
        mark_kb_revision_synced()
        return loaded
    return _reload_non_chroma_bindings()
