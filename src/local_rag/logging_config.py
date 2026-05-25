"""Per-project and bench playground rotating log file handlers."""

from __future__ import annotations

import logging
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

def _log_root() -> Path:
    from local_rag.logger import resolve_log_dir

    return resolve_log_dir()


def _project_log_dir() -> Path:
    return _log_root() / "projects"


def _bench_log_path() -> Path:
    return _log_root() / "bench.log"
_PROJECT_HANDLERS: dict[str, RotatingFileHandler] = {}
_BENCH_HANDLER: RotatingFileHandler | None = None
_HANDLERS_LOCK = threading.Lock()
_PROJECT_LOG_MAX_BYTES = 2 * 1024 * 1024
_PROJECT_LOG_BACKUP_COUNT = 2


class BenchPhaseFilter(logging.Filter):
    """Only emit records tagged with phase=bench* (playground isolation)."""

    def filter(self, record: logging.LogRecord) -> bool:
        from local_rag.logger import log_phase

        phase = getattr(record, "phase", None) or log_phase.get() or ""
        return str(phase).startswith("bench")


def _project_log_path(project_id: str) -> Path:
    safe = project_id.replace("/", "_").replace("\\", "_")
    return _project_log_dir() / f"{safe}.log"


def attach_project_file_handler(project_id: str) -> None:
    """Add or reuse a rotating file handler for a KB project."""
    from local_rag.logger import log

    _project_log_dir().mkdir(parents=True, exist_ok=True)
    path = _project_log_path(project_id)
    with _HANDLERS_LOCK:
        if project_id in _PROJECT_HANDLERS:
            return
        handler = RotatingFileHandler(
            path,
            maxBytes=_PROJECT_LOG_MAX_BYTES,
            backupCount=_PROJECT_LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter(
            fmt="%(asctime)s [%(levelname)-8s] %(name)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        handler.setLevel(logging.DEBUG)
        log.addHandler(handler)
        _PROJECT_HANDLERS[project_id] = handler


def attach_bench_file_handler() -> None:
    """Add rotating handler for optimization bench (phase=bench* lines only)."""
    from local_rag.logger import ContextInjectingFilter, ProjectPhaseFormatter, log

    _log_root().mkdir(parents=True, exist_ok=True)
    global _BENCH_HANDLER
    with _HANDLERS_LOCK:
        if _BENCH_HANDLER is not None:
            return
        handler = RotatingFileHandler(
            _bench_log_path(),
            maxBytes=_PROJECT_LOG_MAX_BYTES,
            backupCount=_PROJECT_LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        handler.setFormatter(ProjectPhaseFormatter(
            fmt="%(asctime)s [%(levelname)-8s] %(name)s:%(lineno)d%(project_id_fmt)s%(phase_fmt)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        handler.setLevel(logging.DEBUG)
        handler.addFilter(ContextInjectingFilter())
        handler.addFilter(BenchPhaseFilter())
        log.addHandler(handler)
        _BENCH_HANDLER = handler


def detach_project_file_handler(project_id: str) -> None:
    """Remove project handler from the shared logger (optional cleanup)."""
    from local_rag.logger import log

    with _HANDLERS_LOCK:
        handler = _PROJECT_HANDLERS.pop(project_id, None)
    if handler is not None:
        log.removeHandler(handler)
        handler.close()
