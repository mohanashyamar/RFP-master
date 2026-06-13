"""Capture smartd logger output into in-process ingest job logs."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from local_rag.logger import LOGGER_NAME


class IngestJobLogHandler(logging.Handler):
    """Routes smartd log records into job["logs"] during a pipeline run."""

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


def ingest_job_progress_callbacks(
    job: dict,
    lock: threading.Lock,
) -> tuple[Callable[..., None], Callable[[str], None]]:
    """Return on_progress / on_note callbacks that append to job logs."""

    def on_progress(
        phase_name: str,
        completed: int,
        total: int,
        **extra: object,
    ) -> None:
        with lock:
            payload: dict[str, object] = {
                "phase": phase_name,
                "completed": completed,
                "total": total,
            }
            for key, value in extra.items():
                if value is not None:
                    payload[key] = value
            job["progress"] = payload
            label = extra.get("file_name") or phase_name
            job["logs"].append(f"[{phase_name}] {completed}/{total} {label}".rstrip())

    def on_note(message: str) -> None:
        stripped = message.rstrip()
        if not stripped:
            return
        with lock:
            job["logs"].append(stripped)

    return on_progress, on_note


@contextmanager
def ingest_job_log_capture(job: dict, lock: threading.Lock) -> Iterator[IngestJobLogHandler]:
    """Attach and detach smartd log routing for the duration of an ingest job."""
    ingest_logger = logging.getLogger(LOGGER_NAME)
    handler = IngestJobLogHandler(job, lock)
    ingest_logger.addHandler(handler)
    try:
        yield handler
    finally:
        ingest_logger.removeHandler(handler)
