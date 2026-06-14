"""KB disk revision marker — cross-process ingest/cache invalidation."""

from __future__ import annotations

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


def bump_kb_revision_marker() -> None:
    """Notify all processes that the on-disk KB changed (must call after index/BM25 writes)."""
    path = config.active_vector_db_path() / KB_REVISION_MARKER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(time.time_ns()), encoding="utf-8")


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
