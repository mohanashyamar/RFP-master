"""
api/routes/logs.py
------------------
GET /api/logs/stream — Server-Sent Events (SSE) live log stream.

On connect:
  1. Backfills the last 100 buffered log entries.
  2. Streams every new log entry in real time.
  3. Sends a "heartbeat" comment every 15 s to keep proxies alive.

Each SSE event is a JSON object:
  { "time": "HH:MM:SS", "level": "INFO|WARNING|ERROR|DEBUG",
    "module": "<python module>", "message": "..." }

The connection is cleaned up automatically when the client disconnects.
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
from datetime import datetime
from pathlib import Path

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from api.deps.admin import require_platform_admin
from api.openapi_responses import RESPONSE_403

from local_rag import config
from local_rag.logger import (
    LOG_FILE,
    add_subscriber,
    get_logging_stream_stats,
    log,
    log_buffer,
    remove_subscriber,
    rotate_app_log_file,
)
from local_rag.retrieval_audit import _audit_path, retrieval_audit_active, rotate_retrieval_audit_log

router = APIRouter(prefix="/api/logs", tags=["logs"])


def _audit_entry_for_ui(event: dict) -> dict:
    """Map Postgres retrieval rows onto the JSONL audit table fields."""
    if event.get("ts") and event.get("tool"):
        return event
    metadata = event.get("metadata") if isinstance(event.get("metadata"), dict) else {}
    query_hash = str(
        event.get("query_sha256_16")
        or metadata.get("query_hash")
        or event.get("resource_id")
        or ""
    )
    return {
        **event,
        "ts": event.get("ts") or event.get("event_time"),
        "tool": event.get("tool") or metadata.get("tool"),
        "status": event.get("status") or metadata.get("status"),
        "result_count": event.get("result_count", metadata.get("result_count")),
        "top_score": event.get("top_score", metadata.get("top_score")),
        "query_sha256_16": query_hash[:16],
        "sources": event.get("sources") or metadata.get("sources") or [],
    }

_HEARTBEAT_INTERVAL = 15.0   # seconds between keep-alive SSE comments
_QUEUE_MAXSIZE      = 200    # per-client buffer; slow clients are dropped


def _blocking_get(q: queue.Queue, timeout: float = _HEARTBEAT_INTERVAL):
    """Blocking queue.get wrapped for run_in_executor."""
    try:
        return q.get(timeout=timeout)
    except queue.Empty:
        return None


def _human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def _file_stat(label: str, path: Path) -> dict:
    if not path.is_file():
        return {"exists": False, "label": label}
    stat = path.stat()
    return {
        "label": label,
        "path": str(path),
        "size_bytes": stat.st_size,
        "size_human": _human_size(stat.st_size),
        "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
    }


@router.get("/status", responses=RESPONSE_403)
async def get_log_status(_: Annotated[None, Depends(require_platform_admin)]) -> dict:
    """Return sizes and metadata for active log files and the live buffer."""
    stream = get_logging_stream_stats()
    return {
        "files": {
            "app": _file_stat("app", Path(LOG_FILE)),
            "audit": _file_stat("audit", _audit_path()),
        },
        "buffer_count": stream["buffer_count"],
        "subscribers": stream["subscribers"],
    }


@router.post("/rotate", responses=RESPONSE_403)
async def rotate_logs(_: Annotated[None, Depends(require_platform_admin)]) -> dict:
    """Rotate app.log and retrieval_audit.jsonl immediately."""
    app_rotated = rotate_app_log_file()
    audit_rotated = rotate_retrieval_audit_log(max_bytes=0)
    log.info("Manual log rotation triggered via API")
    return {"app_log_rotated": app_rotated, "audit_log_rotated": audit_rotated}


@router.get("/tail", responses=RESPONSE_403)
async def tail_log(
    _: Annotated[None, Depends(require_platform_admin)],
    lines: int = 200,
) -> dict:
    """Return the last N lines of logs/app.log."""
    line_count = max(1, min(lines, 2000))
    path = Path(LOG_FILE)
    if not path.is_file():
        return {"lines": [], "total": 0}
    try:
        all_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        log.warning("Log tail read failed path=%s error=%s", path, exc)
        return {"lines": [], "total": 0}
    return {"lines": all_lines[-line_count:], "total": len(all_lines)}


@router.get("/audit", responses=RESPONSE_403)
async def get_retrieval_audit(
    _: Annotated[None, Depends(require_platform_admin)],
    limit: int = 100,
) -> dict:
    """Return recent retrieval audit events (Postgres when enabled, else JSONL tail)."""
    from local_rag.db.audit import query_data_audit_log
    from local_rag.db.postgres import is_postgres_store_enabled

    enabled = retrieval_audit_active()
    row_limit = max(1, min(limit, 500))
    if is_postgres_store_enabled():
        events = query_data_audit_log(action="retrieval_event", limit=row_limit)
        return {
            "enabled": enabled,
            "source": "postgres",
            "entries": [_audit_entry_for_ui(event) for event in events],
        }
    path = _audit_path()
    if not path.is_file():
        return {"enabled": enabled, "source": "jsonl", "entries": []}
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    tail = lines[-row_limit:]
    entries = []
    for line in tail:
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return {
        "enabled": enabled,
        "source": "jsonl",
        "path": str(path),
        "entries": entries,
    }




def _sse_session_still_authorized(request: Request) -> bool:
    """Re-verify bearer JWT / session revocation for long-lived SSE log streams."""
    auth_header = (request.headers.get("authorization") or "").strip()
    token = ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = (request.cookies.get("smartd_access_token") or "").strip()
    if not token:
        # API-key or test-bypassed admin session
        from local_rag.security.api_key_registry import get_request_api_key_scope

        scope = get_request_api_key_scope()
        return scope is not None and "*" in scope
    try:
        from local_rag.security.jwt_auth import decode_access_token

        claims = decode_access_token(token)
        jti = str(claims.get("jti") or "").strip()
        if jti:
            try:
                from local_rag.security.token_revocation import is_token_revoked

                if is_token_revoked(jti):
                    return False
            except ImportError:
                pass
        return bool(claims.get("sub"))
    except Exception:
        return False


@router.get("/stream", responses=RESPONSE_403)
async def stream_logs(
    request: Request,
    _: Annotated[None, Depends(require_platform_admin)],
):
    """
    SSE endpoint — connect once and receive all backend log lines in real time.
    The browser's EventSource API reconnects automatically on drop.
    """
    q: queue.Queue = queue.Queue(maxsize=_QUEUE_MAXSIZE)
    add_subscriber(q)
    client_ip = None if request.client is None else request.client.host
    log.debug("Log stream connected ip=%s", client_ip)

    async def generator():
        try:
            # ── Backfill: replay the last 100 stored entries ───────────────
            for entry in list(log_buffer)[-100:]:
                yield f"data: {json.dumps(entry)}\n\n"

            # ── Live stream ────────────────────────────────────────────────
            loop = asyncio.get_running_loop()
            reauth_interval = max(
                5.0,
                float(os.getenv("LOG_STREAM_REAUTH_INTERVAL_SECONDS", "30") or "30"),
            )
            last_reauth = loop.time()
            while True:
                if await request.is_disconnected():
                    break
                now = loop.time()
                if now - last_reauth >= reauth_interval:
                    if not _sse_session_still_authorized(request):
                        yield 'event: auth_revoked\ndata: {"detail": "Session revoked or expired."}\n\n'
                        break
                    last_reauth = now
                entry = await loop.run_in_executor(None, _blocking_get, q)
                if entry is None:
                    # No new log within heartbeat window — send keep-alive
                    yield ": heartbeat\n\n"
                else:
                    yield f"data: {json.dumps(entry)}\n\n"
        finally:
            remove_subscriber(q)
            log.debug("Log stream disconnected ip=%s", client_ip)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control":    "no-cache",
            "X-Accel-Buffering": "no",       # disable nginx response buffering
            "Connection":       "keep-alive",
        },
    )
