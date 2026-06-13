"""Track background ingest threads for graceful API shutdown."""

from __future__ import annotations

import threading
from typing import Callable

from local_rag.logger import log

_shutdown_event = threading.Event()
_active_lock = threading.Lock()
_active_threads: set[threading.Thread] = set()


def is_shutting_down() -> bool:
    return _shutdown_event.is_set()


def start_ingest_thread(
    target: Callable[..., None],
    args: tuple = (),
    *,
    name: str | None = None,
) -> threading.Thread:
    """Start a non-daemon ingest worker and register it for shutdown join."""

    def _run() -> None:
        try:
            target(*args)
        finally:
            with _active_lock:
                _active_threads.discard(thread)
            log.debug("Ingest thread finished name=%s", thread.name)

    thread = threading.Thread(target=_run, name=name, daemon=False)
    with _active_lock:
        _active_threads.add(thread)
    thread.start()
    log.info("Ingest thread started name=%s active=%d", thread.name, len(_active_threads))
    return thread


def join_active_ingest_threads(timeout_seconds: float = 120.0) -> None:
    """Signal shutdown and wait for registered ingest threads to finish."""
    _shutdown_event.set()
    with _active_lock:
        threads = list(_active_threads)
    if not threads:
        return
    log.info("Shutdown: waiting for %d ingest thread(s) timeout=%.0fs", len(threads), timeout_seconds)
    per_thread = timeout_seconds / len(threads)
    for thread in threads:
        thread.join(timeout=per_thread)
        if thread.is_alive():
            log.warning("Ingest thread did not finish within timeout name=%s", thread.name)
