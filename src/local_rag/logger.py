"""
Centralized logging for SmartD / RAG Studio.

Provides:
  1. Rich terminal output (stderr) when LOG_FORMAT != json.
  2. Structured JSON output (stdout) when LOG_FORMAT=json.
  3. Rotating file logging (logs/app.log) via non-blocking QueueHandler/QueueListener.
  4. Optional per-project logs (logs/projects/<id>.log).
  5. In-memory ring buffer + subscriber queues for SSE live streaming.

MCP servers must keep stdout reserved for JSON-RPC protocol messages.
"""

from __future__ import annotations

import atexit
import collections
import contextvars
import json
import logging
import os
import queue as _queue
import re
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from pathlib import Path
from typing import Any, Iterator

from rich.console import Console
from rich.logging import RichHandler

_cached_log_dir: Path | None = None
_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "WARN", "ERROR", "CRITICAL"})


def resolve_log_level(env_var: str, *, fallback: int = logging.INFO) -> int:
    """Resolve a logging level from an environment variable with a safe fallback."""
    raw = os.getenv(env_var, "").strip().upper()
    if raw in _VALID_LOG_LEVELS:
        return int(getattr(logging, raw))
    return fallback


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


# Linear-time patterns for log redaction (not strict RFC 5322 validation).
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
_COOKIE_HEADER_RE = re.compile(r"\b(Set-Cookie|Cookie)\s*:\s*[^\r\n]+", re.IGNORECASE)
_OAUTH_QUERY_RE = re.compile(
    r"([?&])(code|state|access_token|refresh_token|id_token|token)=([^&\s]+)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"[^\s@]{3,}@[^\s@]+\.[^\s@]{2,}", re.IGNORECASE)
_BEARER_RE = re.compile(r"Bearer\s+\S+", re.IGNORECASE)
_API_KEY_RE = re.compile(
    r"(api[_\-]?key|secret|token|password)\s*[=:]\s*[^\s&]+",
    re.IGNORECASE,
)


def redact_sensitive_log_message(message: str) -> str:
    """Mask JWTs, cookies, OAuth query params, emails, bearer tokens, and secrets."""
    redacted = _JWT_RE.sub("[REDACTED_JWT]", message)
    redacted = _COOKIE_HEADER_RE.sub(r"\1: [REDACTED]", redacted)
    redacted = _OAUTH_QUERY_RE.sub(r"\1\2=[REDACTED]", redacted)
    redacted = _BEARER_RE.sub("Bearer [REDACTED]", redacted)
    redacted = _EMAIL_RE.sub(lambda match: match.group(0)[:3] + "***@***", redacted)
    redacted = _API_KEY_RE.sub(r"\1=[REDACTED]", redacted)
    return redacted


class SensitiveDataFilter(logging.Filter):
    """Redact PII/secrets before persistent, console, or streamed log handlers emit."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_sensitive_log_message(record.getMessage())
        record.args = ()
        if record.exc_text:
            record.exc_text = redact_sensitive_log_message(record.exc_text)
        elif record.exc_info:
            formatted = logging.Formatter().formatException(record.exc_info)
            record.exc_text = redact_sensitive_log_message(formatted)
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
        "message": redact_sensitive_log_message(record.getMessage()),
        "request_id": getattr(record, "request_id", "") or log_request_id.get() or "",
        "org_id": getattr(record, "org_id", "") or _resolve_org_id(),
        "project_id": getattr(record, "project_id", "") or log_project_id.get() or "",
        "phase": getattr(record, "phase", "") or log_phase.get() or "",
        "module": record.module,
        "func": record.funcName,
        "lineno": record.lineno,
    }
    if record.exc_text:
        payload["exc"] = redact_sensitive_log_message(record.exc_text)
    elif record.exc_info:
        formatted = logging.Formatter().formatException(record.exc_info)
        payload["exc"] = redact_sensitive_log_message(formatted)
    return payload


class JsonStdoutHandler(logging.Handler):
    """JSON lines to stdout when LOG_FORMAT=json (k8s / observability stacks)."""

    def emit(self, record: logging.LogRecord) -> None:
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


class _NonBlockingQueueHandler(QueueHandler):
    """QueueHandler that never blocks the event loop if the queue fills up."""

    def enqueue(self, record: logging.LogRecord) -> None:
        try:
            self.queue.put_nowait(record)
        except _queue.Full:
            pass


LOGGER_NAME = "smartd"

log = logging.getLogger(LOGGER_NAME)
log.setLevel(logging.DEBUG)

_file_log_queue: _queue.Queue[logging.LogRecord] | None = None
_file_queue_listener: QueueListener | None = None
_file_handler: RotatingFileHandler | None = None
_listener_lock = threading.Lock()


def _shutdown_file_queue_listener() -> None:
    global _file_queue_listener
    with _listener_lock:
        listener = _file_queue_listener
        _file_queue_listener = None
    if listener is not None:
        try:
            listener.stop()
        except Exception:
            pass


def flush_app_log_queue(timeout: float = 2.0) -> None:
    """Drain queued file log records and flush the underlying file handler."""
    q = _file_log_queue
    deadline = time.monotonic() + max(0.0, timeout)
    if q is not None:
        while not q.empty() and time.monotonic() < deadline:
            time.sleep(0.01)
    handler = _file_handler
    if handler is not None:
        handler.acquire()
        try:
            handler.flush()
        finally:
            handler.release()


def configure_logger_handlers(target_logger: logging.Logger | None = None) -> None:
    """Attach console/JSON, async rotating file, and in-memory handlers."""
    global _file_log_queue, _file_queue_listener, _file_handler

    target = target_logger or log
    _shutdown_file_queue_listener()
    for existing in list(target.handlers):
        target.removeHandler(existing)
        try:
            existing.close()
        except Exception:
            pass

    ctx_filter = ContextInjectingFilter()
    pii_filter = SensitiveDataFilter()
    console_level = resolve_log_level("LOG_LEVEL", fallback=logging.INFO)
    file_level = resolve_log_level("LOG_FILE_LEVEL", fallback=console_level)
    mem_level = resolve_log_level("LOG_MEM_LEVEL", fallback=console_level)
    is_json = os.getenv("LOG_FORMAT", "").strip().lower() == "json"

    if is_json:
        json_handler = JsonStdoutHandler()
        json_handler.setLevel(console_level)
        json_handler.addFilter(ctx_filter)
        json_handler.addFilter(pii_filter)
        target.addHandler(json_handler)
    else:
        console = Console(stderr=True)
        rich_handler = RichHandler(
            console=console,
            show_time=True,
            show_path=False,
            markup=True,
        )
        rich_handler.setLevel(console_level)
        rich_handler.addFilter(ctx_filter)
        rich_handler.addFilter(pii_filter)
        target.addHandler(rich_handler)

    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(
        ProjectPhaseFormatter(
            fmt=(
                "%(asctime)s [%(levelname)-8s] %(name)s:%(lineno)d"
                "%(project_id_fmt)s%(phase_fmt)s%(request_id_fmt)s"
                "%(org_id_fmt)s%(component_fmt)s - %(message)s"
            ),
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    file_handler.setLevel(file_level)

    file_queue: _queue.Queue[logging.LogRecord] = _queue.Queue(maxsize=10000)
    queue_handler = _NonBlockingQueueHandler(file_queue)
    queue_handler.setLevel(file_level)
    queue_handler.addFilter(ctx_filter)
    queue_handler.addFilter(pii_filter)

    listener = QueueListener(file_queue, file_handler, respect_handler_level=True)
    listener.start()

    _file_log_queue = file_queue
    _file_handler = file_handler
    with _listener_lock:
        _file_queue_listener = listener

    mem_handler = InMemoryLogHandler()
    mem_handler.setLevel(mem_level)
    mem_handler.addFilter(ctx_filter)
    mem_handler.addFilter(pii_filter)

    target.addHandler(queue_handler)
    target.addHandler(mem_handler)
    target.propagate = False


atexit.register(_shutdown_file_queue_listener)

if not log.handlers:
    configure_logger_handlers(log)


def _handlers_for_app_log() -> list[RotatingFileHandler]:
    """All rotating handlers writing to LOG_FILE (direct or queue-backed)."""
    target = LOG_FILE.resolve()
    candidates: list[logging.Handler] = list(log.handlers)
    listener = _file_queue_listener
    if listener is not None:
        candidates.extend(listener.handlers)
    found: list[RotatingFileHandler] = []
    seen: set[int] = set()
    for handler in candidates:
        if id(handler) in seen:
            continue
        if isinstance(handler, RotatingFileHandler) and Path(handler.baseFilename).resolve() == target:
            seen.add(id(handler))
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
        handler.acquire()
        try:
            if handler.stream is None:
                handler.stream = handler._open()
        finally:
            handler.release()


def rotate_app_log_file() -> bool:
    """
    Force rotation of logs/app.log.

    Flushes queued records and closes every handler stream on that path first so
    rotation works reliably across platforms when multiple handlers share the file.
    """
    flush_app_log_queue()
    handlers = _handlers_for_app_log()
    if not handlers:
        return False
    _close_rotating_handler_streams(handlers)
    try:
        handlers[0].acquire()
        try:
            handlers[0].doRollover()
        finally:
            handlers[0].release()
    except OSError:
        log.warning("App log rotation failed (file locked or missing)", exc_info=True)
        _reopen_rotating_handler_streams(handlers)
        return False
    _reopen_rotating_handler_streams(handlers)
    return True
