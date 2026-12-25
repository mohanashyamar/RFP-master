"""KB disk revision marker — cross-process ingest/cache invalidation."""

from __future__ import annotations

import os
import threading
import time

from local_rag import config
from local_rag.logger import log

KB_REVISION_MARKER = ".kb_epoch"
_last_synced_kb_revision: str = ""
_revision_lock = threading.RLock()


def read_kb_revision_marker() -> str:
    path = config.active_vector_db_path() / KB_REVISION_MARKER
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _redis_epoch_key() -> str:
    try:
        from local_rag.org.context import get_active_org_id
        from local_rag.runtime_config.access import active_rag_config

        cfg = active_rag_config()
        oid = (get_active_org_id() or "").strip()
        coll = cfg.active_collection_name()
        return f"kb:epoch:{oid}:{coll}" if oid else f"kb:epoch:{coll}"
    except Exception:
        return f"kb:epoch:{config.active_vector_db_path()}"


def read_effective_kb_epoch() -> str:
    """Read KB revision epoch from Redis when configured, falling back to local .kb_epoch."""
    url = os.getenv("REDIS_URL", "").strip()
    if url:
        try:
            import redis

            val = redis.from_url(url, decode_responses=True).get(_redis_epoch_key())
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
            import redis

            redis.from_url(url, decode_responses=True).set(_redis_epoch_key(), epoch)
        except Exception:
            pass


def mark_kb_revision_synced() -> None:
    global _last_synced_kb_revision
    with _revision_lock:
        _last_synced_kb_revision = read_kb_revision_marker()


def last_synced_kb_revision() -> str:
    with _revision_lock:
        return _last_synced_kb_revision


def set_last_synced_kb_revision(value: str) -> None:
    global _last_synced_kb_revision
    with _revision_lock:
        _last_synced_kb_revision = value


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
    If another process updated the index on disk, reload stale in-process handles.

    Safe to call often; returns immediately when the revision marker is unchanged.
    """
    current = read_kb_revision_marker()
    previous = last_synced_kb_revision()
    if current == previous:
        return True
    log.info(
        f"[vectorstore] KB disk revision changed ({previous!r} -> {current!r}); "
        "rebinding index providers."
    )
    from local_rag.index.registry import resolve_backend_name
    from local_rag.retrieval.search_orchestrator import SearchOrchestrator

    backend = resolve_backend_name(_active_index_config())
    SearchOrchestrator().reload_providers()
    if backend == "chroma":
        from local_rag.vectorstore.cache import get_db

        return get_db().load(force=True)
    return _reload_non_chroma_bindings()
