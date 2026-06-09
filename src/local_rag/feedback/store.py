"""Persist user feedback on retrieval and generation answers."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_store_lock = threading.Lock()


def _feedback_enabled() -> bool:
    return os.getenv("FEEDBACK_STORE_ENABLED", "1").strip().lower() not in {"0", "false", "no"}


def _feedback_path() -> Path:
    from local_rag import config

    log_dir = getattr(config, "LOG_DIR", Path("logs"))
    return Path(log_dir) / "feedback.jsonl"


def _hash_query(query: str) -> str:
    return hashlib.sha256((query or "").encode("utf-8")).hexdigest()[:16]


def record_feedback(
    *,
    rating: int,
    query: str,
    project_id: str | None = None,
    org_id: str | None = None,
    answer: str | None = None,
    result_ids: list[str] | None = None,
    sources: list[str] | None = None,
    correction: str | None = None,
    actor: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append one feedback event and return the stored record."""
    if not _feedback_enabled():
        return {"stored": False}
    entry: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rating": int(rating),
        "query_sha256_16": _hash_query(query),
        "query_preview": (query or "")[:160],
    }
    if project_id:
        entry["project_id"] = project_id
    if org_id:
        entry["org_id"] = org_id
    if answer:
        entry["answer_preview"] = answer[:500]
    if result_ids:
        entry["result_ids"] = list(result_ids)
    if sources:
        entry["sources"] = sorted({s for s in sources if s})
    if correction:
        entry["correction"] = correction[:2000]
    if actor:
        entry["actor"] = actor
    if extra:
        entry.update(extra)
    path = _feedback_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _store_lock:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    entry["stored"] = True
    return entry
