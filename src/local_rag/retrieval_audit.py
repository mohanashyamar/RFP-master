"""
core/retrieval_audit.py
-------------------------
Structured audit logging for MCP retrieval (no full passage bodies by default).
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from local_rag import config

_rotation_lock = threading.Lock()
_last_rotation_check: float = 0.0
_ROTATION_CHECK_INTERVAL_S = 300.0


def _audit_enabled() -> bool:
    return bool(getattr(config, "RETRIEVAL_AUDIT_ENABLED", False))


def _audit_path() -> Path:
    log_dir = getattr(config, "LOG_DIR", Path("logs"))
    return Path(log_dir) / "retrieval_audit.jsonl"


def rotate_retrieval_audit_log(*, max_bytes: int = 5_000_000) -> bool:
    """
    Rotate ``retrieval_audit.jsonl`` when it exceeds ``max_bytes``.

    Returns True when a rotation occurred.
    """
    path = _audit_path()
    if not path.is_file() or path.stat().st_size <= max_bytes:
        return False
    rotated = path.with_suffix(".jsonl.1")
    if rotated.is_file():
        rotated.unlink()
    path.rename(rotated)
    return True


def _hash_query(query: str) -> str:
    return hashlib.sha256((query or "").encode("utf-8")).hexdigest()[:16]


def _maybe_rotate_audit_log() -> None:
    global _last_rotation_check
    now = time.monotonic()
    if now - _last_rotation_check < _ROTATION_CHECK_INTERVAL_S:
        return
    with _rotation_lock:
        if now - _last_rotation_check < _ROTATION_CHECK_INTERVAL_S:
            return
        _last_rotation_check = now
    rotate_retrieval_audit_log()


def log_retrieval_event(
    *,
    tool: str,
    query: str,
    status: str,
    result_count: int,
    sources: list[str],
    top_score: float | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    if not _audit_enabled():
        return
    _maybe_rotate_audit_log()
    entry: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tool": tool,
        "query_sha256_16": _hash_query(query),
        "status": status,
        "result_count": result_count,
        "sources": sorted({s for s in sources if s}),
    }
    if top_score is not None:
        entry["top_score"] = round(float(top_score), 4)
    if extra:
        entry.update(extra)
    path = _audit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
