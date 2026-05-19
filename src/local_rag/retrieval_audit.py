"""
core/retrieval_audit.py
-------------------------
Structured audit logging for MCP retrieval (no full passage bodies by default).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from local_rag import config


def _audit_enabled() -> bool:
    return bool(getattr(config, "RETRIEVAL_AUDIT_ENABLED", False))


def _audit_path() -> Path:
    log_dir = getattr(config, "LOG_DIR", Path("logs"))
    return Path(log_dir) / "retrieval_audit.jsonl"


def _hash_query(query: str) -> str:
    return hashlib.sha256((query or "").encode("utf-8")).hexdigest()[:16]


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
