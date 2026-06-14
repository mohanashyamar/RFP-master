"""Background scheduler for per-org audit log retention purges."""

from __future__ import annotations

import os
import threading
import time

from local_rag.db.audit_retention import purge_expired_audit_logs_all_orgs
from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log

_scheduler_thread: threading.Thread | None = None
_scheduler_stop = threading.Event()
_scheduler_lock = threading.Lock()


def audit_retention_purge_interval_seconds() -> int:
    raw = os.getenv("AUDIT_RETENTION_PURGE_INTERVAL_HOURS", "24").strip()
    try:
        hours = max(1, int(raw))
    except ValueError:
        hours = 24
    return hours * 3600


def run_audit_retention_purge_once() -> dict[str, int]:
    if not is_postgres_store_enabled():
        return {}
    totals = purge_expired_audit_logs_all_orgs()
    deleted = sum(totals.values())
    if deleted:
        log.info("Audit retention purge complete deleted=%d orgs=%d", deleted, len(totals))
    return totals


def start_audit_retention_scheduler() -> None:
    global _scheduler_thread
    if not is_postgres_store_enabled():
        return
    with _scheduler_lock:
        if _scheduler_thread is not None and _scheduler_thread.is_alive():
            return
        _scheduler_stop.clear()
        thread = threading.Thread(
            target=_scheduler_loop,
            name="audit-retention-purge",
            daemon=True,
        )
        thread.start()
        _scheduler_thread = thread
        log.info(
            "Audit retention scheduler started interval_hours=%s",
            os.getenv("AUDIT_RETENTION_PURGE_INTERVAL_HOURS", "24"),
        )


def shutdown_audit_retention_scheduler() -> None:
    global _scheduler_thread
    with _scheduler_lock:
        _scheduler_stop.set()
        thread = _scheduler_thread
        _scheduler_thread = None
    if thread is not None and thread.is_alive():
        thread.join(timeout=5.0)


def _scheduler_loop() -> None:
    interval = audit_retention_purge_interval_seconds()
    while not _scheduler_stop.is_set():
        try:
            run_audit_retention_purge_once()
        except Exception:
            log.exception("Audit retention scheduled purge failed")
        if _scheduler_stop.wait(interval):
            break
