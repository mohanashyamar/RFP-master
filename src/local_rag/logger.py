"""
Centralized logging for SmartD / RAG Studio.

Provides:
  1. Rich terminal output (stderr).
  2. Rotating file logging (logs/app.log).
  3. Optional per-project logs (logs/projects/<id>.log).
  4. In-memory ring buffer + subscriber queues for SSE live streaming.

MCP servers must keep stdout reserved for JSON-RPC protocol messages.
"""

from __future__ import annotations

import collections
import contextvars
import logging
import os
import re
import queue as _queue
import threading
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import Any, Iterator

from rich.console import Console
from rich.logging import RichHandler

_cached_log_dir: Path | None = None


def resolve_log_dir() -> Path:
    """Resolve log directory from env or active RAGConfig (reload-safe)."""
    global _cached_log_dir
    if _cached_log_dir is not None:
        return _cached_log_dir
    raw = os.getenv("LOG_DIR", "").strip()
    if raw:
        path = Path(raw)
        _cached_log_dir = path if path.is_absolute() else Path.cwd() / path
    else:
        try:
            from local_rag.runtime_config.paths import active_log_dir

            _cached_log_dir = active_log_dir()
        except Exception:
            _cached_log_dir = Path("logs")
    return _cached_log_dir


def configure_log_dir(log_dir: Path | str | None = None) -> None:
    """Update log paths after settings reload (optional explicit directory)."""
    global _cached_log_dir, LOG_DIR, LOG_FILE
    if log_dir is not None:
        _cached_log_dir = Path(log_dir)
    else:
        _cached_log_dir = None
        _cached_log_dir = resolve_log_dir()
    LOG_DIR = _cached_log_dir
    LOG_FILE = LOG_DIR / "app.log"
    LOG_DIR.mkdir(parents=True, exist_ok=True)


LOG_DIR = resolve_log_dir()
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "app.log"

log_project_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_project_id", default=None)
log_phase: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_phase", default=None)
log_component: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_component", default=None)
log_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_request_id", default=None)
log_org_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_org_id", default=None)

log_buffer: collections.deque = collections.deque(maxlen=500)
_subscribers: list[_queue.Queue] = []
_subscribers_lock = threading.Lock()


def _resolve_org_id() -> str:
    """Explicit log org context, else active org runtime context."""
    oid = log_org_id.get()
    if oid:
        return oid
    try:
        from local_rag.org.context import get_active_org_id

        return get_active_org_id() or ""
    except ImportError:
        return ""


def get_log_context() -> dict[str, str | None]:
    return {
        "project_id": log_project_id.get(),
        "phase": log_phase.get(),
        "component": log_component.get(),
        "request_id": log_request_id.get(),
        "org_id": _resolve_org_id() or None,
    }


def get_logging_stream_stats() -> dict[str, int]:
    """In-memory ring buffer size and live SSE subscriber count."""
    with _subscribers_lock:
        sub_count = len(_subscribers)
    return {"buffer_count": len(log_buffer), "subscribers": sub_count}


@contextmanager
def log_context(
    *,
    project_id: str | None = None,
    phase: str | None = None,
    component: str | None = None,
    org_id: str | None = None,
) -> Iterator[None]:
    """Set optional structured fields for downstream handlers."""
    tokens: list[tuple[contextvars.ContextVar[Any], contextvars.Token[Any]]] = []
    if project_id is not None:
        tokens.append((log_project_id, log_project_id.set(project_id)))
    if phase is not None:
        tokens.append((log_phase, log_phase.set(phase)))
    if component is not None:
        tokens.append((log_component, log_component.set(component)))
    if org_id is not None:
        tokens.append((log_org_id, log_org_id.set(org_id)))
    try:
        yield
    finally:
        for var, token in tokens:
            var.reset(token)


def add_subscriber(q: _queue.Queue) -> None:
    with _subscribers_lock:
        _subscribers.append(q)


def remove_subscriber(q: _queue.Queue) -> None:
    with _subscribers_lock:
        try:
            _subscribers.remove(q)
        except ValueError:
            pass


class ContextInjectingFilter(logging.Filter):
    """Attach contextvars to LogRecord for formatters."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.project_id = log_project_id.get() or ""
        record.phase = log_phase.get() or ""
        record.component = log_component.get() or ""
        record.request_id = log_request_id.get() or ""
        record.org_id = _resolve_org_id()
        return True


# Linear-time pattern for log redaction (not strict RFC 5322 validation).
_EMAIL_RE = re.compile(r"[^\s@]{3,}@[^\s@]+\.[^\s@]{2,}", re.IGNORECASE)
_BEARER_RE = re.compile(r"Bearer\s+\S+", re.IGNORECASE)
_API_KEY_RE = re.compile(
    r"(api[_\-]?key|secret|token|password)\s*[=:]\s*\S+",
    re.IGNORECASE,
)


def redact_sensitive_log_message(message: str) -> str:
    """Mask emails, bearer tokens, and credential key/value pairs in log text."""
    redacted = _EMAIL_RE.sub(lambda match: match.group(0)[:3] + "***@***", message)
    redacted = _BEARER_RE.sub("Bearer [REDACTED]", redacted)
    redacted = _API_KEY_RE.sub(r"\1=[REDACTED]", redacted)
    return redacted


class SensitiveDataFilter(logging.Filter):
    """Redact PII/secrets before persistent or streamed log handlers emit."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_sensitive_log_message(record.getMessage())
        record.args = ()
        return True


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def build_json_log_payload(record: logging.LogRecord) -> dict[str, Any]:
    """Enterprise JSON log line for stdout shippers (ELK/Datadog)."""
    payload: dict[str, Any] = {
        "ts": _utc_timestamp(),
        "level": record.levelname,
        "logger": record.name,
        "component": getattr(record, "component", "") or log_component.get() or "",
        "message": record.getMessage(),
        "request_id": getattr(record, "request_id", "") or log_request_id.get() or "",
        "org_id": getattr(record, "org_id", "") or _resolve_org_id(),
        "project_id": getattr(record, "project_id", "") or log_project_id.get() or "",
        "phase": getattr(record, "phase", "") or log_phase.get() or "",
        "module": record.module,
        "func": record.funcName,
        "lineno": record.lineno,
    }
    if record.exc_info:
        payload["exc"] = logging.Formatter().formatException(record.exc_info)
    return payload


class JsonStdoutHandler(logging.Handler):
    """JSON lines to stdout when LOG_FORMAT=json (k8s / observability stacks)."""

    def emit(self, record: logging.LogRecord) -> None:
        import json
        import sys

        try:
            payload = build_json_log_payload(record)
            sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except Exception:
            self.handleError(record)


class InMemoryLogHandler(logging.Handler):
    """Ring buffer + SSE fan-out with optional project/phase fields."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            entry: dict[str, object] = {
                "time": datetime.now().strftime("%H:%M:%S"),
                "level": record.levelname,
                "module": record.module,
                "message": record.getMessage(),
                "source": "API",
                "lineno": record.lineno,
            }
            pid = getattr(record, "project_id", None) or log_project_id.get()
            phase = getattr(record, "phase", None) or log_phase.get()
            req_id = getattr(record, "request_id", None) or log_request_id.get()
            org_id = getattr(record, "org_id", None) or _resolve_org_id()
            component = getattr(record, "component", None) or log_component.get()
            if pid:
                entry["project_id"] = pid
            if phase:
                entry["phase"] = phase
            if req_id:
                entry["request_id"] = req_id
            if org_id:
                entry["org_id"] = org_id
            if component:
                entry["component"] = component
            log_buffer.append(entry)
            with _subscribers_lock:
                dead: list[_queue.Queue] = []
                for q in _subscribers:
                    try:
                        q.put_nowait(entry)
                    except _queue.Full:
                        dead.append(q)
                for q in dead:
                    _subscribers.remove(q)
        except Exception:
            self.handleError(record)


def _build_file_formatter() -> logging.Formatter:
    return logging.Formatter(
        fmt=(
            "%(asctime)s [%(levelname)-8s] %(name)s:%(lineno)d"
            "%(project_id_fmt)s%(phase_fmt)s - %(message)s"
        ),
        datefmt="%Y-%m-%d %H:%M:%S",
    )


class ProjectPhaseFormatter(logging.Formatter):
    """File formatter that includes project_id and phase when set."""

    def format(self, record: logging.LogRecord) -> str:
        pid = getattr(record, "project_id", "") or ""
        phase = getattr(record, "phase", "") or ""
        req = getattr(record, "request_id", "") or ""
        org = getattr(record, "org_id", "") or ""
        component = getattr(record, "component", "") or ""
        record.project_id_fmt = f" project={pid}" if pid else ""
        record.phase_fmt = f" phase={phase}" if phase else ""
        record.request_id_fmt = f" req={req}" if req else ""
        record.org_id_fmt = f" org={org}" if org else ""
        record.component_fmt = f" component={component}" if component else ""
        return super().format(record)


LOGGER_NAME = "smartd"

log = logging.getLogger(LOGGER_NAME)
log.setLevel(logging.DEBUG)

if not log.handlers:
    _ctx_filter = ContextInjectingFilter()
    _pii_filter = SensitiveDataFilter()
    _console = Console(stderr=True)
    _rich_handler = RichHandler(
        console=_console,
        show_time=True,
        show_path=False,
        markup=True,
    )
    _console_level = getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO)
    _rich_handler.setLevel(_console_level)
    _rich_handler.addFilter(_ctx_filter)
    _file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    _file_handler.setFormatter(ProjectPhaseFormatter(
        fmt=(
            "%(asctime)s [%(levelname)-8s] %(name)s:%(lineno)d"
            "%(project_id_fmt)s%(phase_fmt)s%(request_id_fmt)s"
            "%(org_id_fmt)s%(component_fmt)s - %(message)s"
        ),
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    _file_handler.setLevel(logging.DEBUG)
    _file_handler.addFilter(_ctx_filter)
    _file_handler.addFilter(_pii_filter)
    _mem_handler = InMemoryLogHandler()
    _mem_handler.setLevel(logging.DEBUG)
    _mem_handler.addFilter(_ctx_filter)
    _mem_handler.addFilter(_pii_filter)
    log.addHandler(_rich_handler)
    log.addHandler(_file_handler)
    log.addHandler(_mem_handler)
    if os.getenv("LOG_FORMAT", "").strip().lower() == "json":
        _json_handler = JsonStdoutHandler()
        _json_handler.setLevel(_console_level)
        _json_handler.addFilter(_ctx_filter)
        _json_handler.addFilter(_pii_filter)
        log.addHandler(_json_handler)
    log.propagate = False


def _handlers_for_app_log() -> list[RotatingFileHandler]:
    """All rotating handlers writing to ``LOG_FILE``."""
    target = LOG_FILE.resolve()
    found: list[RotatingFileHandler] = []
    for handler in log.handlers:
        if isinstance(handler, RotatingFileHandler) and Path(handler.baseFilename).resolve() == target:
            found.append(handler)
    return found


def _close_rotating_handler_streams(handlers: list[RotatingFileHandler]) -> None:
    for handler in handlers:
        handler.acquire()
        try:
            if handler.stream:
                handler.stream.close()
                handler.stream = None
        finally:
            handler.release()


def _reopen_rotating_handler_streams(handlers: list[RotatingFileHandler]) -> None:
    for handler in handlers:
        if handler.stream is None:
            handler.stream = handler._open()


def rotate_app_log_file() -> bool:
    """
    Force rotation of ``logs/app.log``.

    Closes every handler stream on that path first so rotation works on Windows
    when multiple handlers share the same file.
    """
    handlers = _handlers_for_app_log()
    if not handlers:
        return False
    _close_rotating_handler_streams(handlers)
    try:
        handlers[0].doRollover()
    except OSError:
        log.warning("App log rotation failed (file locked or missing)", exc_info=True)
        _reopen_rotating_handler_streams(handlers)
        return False
    _reopen_rotating_handler_streams(handlers)
    return True
