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
    """Notify all processes that the on-disk KB changed (must call after Chroma/BM25 writes)."""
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


def sync_vectorstore_if_kb_rebuilt_externally() -> bool:
    """
    If another process updated Chroma/BM25 on disk, re-run load() for stale handles.

    Safe to call often; returns immediately when the revision marker is unchanged.
    """
    from local_rag.vectorstore.cache import get_db

    current = read_kb_revision_marker()
    previous = last_synced_kb_revision()
    if current == previous:
        return True
    log.info(
        f"[vectorstore] KB disk revision changed ({previous!r} -> {current!r}); "
        "rebinding Chroma + BM25."
    )
    from local_rag.retrieval.search_orchestrator import SearchOrchestrator

    SearchOrchestrator().reload_providers()
    # Incremental ingest updates Chroma on disk; in-place sidecar refresh leaves a
    # stale collection handle and can cause "Error finding id" on query.
    return get_db().load(force=True)
