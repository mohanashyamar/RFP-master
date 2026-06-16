"""
core/retrieval_audit.py
-------------------------
Structured audit logging for MCP retrieval (no full passage bodies by default).
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from local_rag import config
from local_rag.logger import log

_rotation_lock = threading.Lock()
_last_rotation_check: float = 0.0
_ROTATION_CHECK_INTERVAL_S = 300.0


def _legacy_audit_enabled_value() -> str | None:
    env = os.getenv("RETRIEVAL_AUDIT_ENABLED")
    if env is not None and str(env).strip():
        return env
    mod_val = getattr(config, "RETRIEVAL_AUDIT_ENABLED", None)
    if mod_val is None:
        return None
    return "1" if mod_val else "0"


def resolve_retrieval_audit_mode() -> str:
    from local_rag.retrieval.adaptive_policy import parse_adaptive_mode_env

    explicit = os.getenv("RETRIEVAL_AUDIT_MODE", "").strip() or None
    try:
        from local_rag.runtime_config.access import active_rag_config

        default_mode = active_rag_config().security.retrieval_audit_mode
    except Exception:
        default_mode = "on"
    return parse_adaptive_mode_env(
        explicit,
        _legacy_audit_enabled_value() if not explicit else None,
        default=default_mode,
    )


def retrieval_audit_active() -> bool:
    from local_rag.retrieval.adaptive_policy import should_write_retrieval_audit

    return should_write_retrieval_audit(resolve_retrieval_audit_mode())


def _audit_enabled() -> bool:
    return retrieval_audit_active()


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
    extra_data = dict(extra or {})
    org_id = str(extra_data.get("org_id") or "").strip()
    if not org_id:
        from local_rag.org.context import get_active_org_id

        org_id = (get_active_org_id() or "").strip()
    from local_rag.db.postgres import is_postgres_store_enabled

    if is_postgres_store_enabled():
        if not org_id:
            log.warning("[audit] Retrieval audit skipped: org_id required when PROJECT_STORE=postgres")
            return
        from local_rag.db.audit import audit_log, query_text_hash

        metadata: dict[str, Any] = {
            "tool": tool,
            "query_hash": query_text_hash(query),
            "status": status,
            "result_count": result_count,
            "sources": sorted({s for s in sources if s}),
            "top_score": round(float(top_score), 4) if top_score is not None else None,
        }
        metadata.update({k: v for k, v in extra_data.items() if k != "org_id"})
        audit_log(
            action="retrieval_event",
            org_id=org_id,
            resource_type="retrieval",
            resource_id=query_text_hash(query),
            metadata=metadata,
        )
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
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        log.error("[audit] Retrieval audit write failed: %s", exc)
