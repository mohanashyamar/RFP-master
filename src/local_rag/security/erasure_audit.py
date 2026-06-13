"""Append-only audit log for GDPR-style data erasure events."""

from __future__ import annotations

import hashlib
import json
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
_DEFAULT_MAX_BYTES = 5_000_000
_CHAIN_FILE = "erasure_audit.chain"


def _audit_enabled() -> bool:
    return bool(getattr(config, "ERASURE_AUDIT_ENABLED", True))


def _audit_dir() -> Path:
    log_dir = getattr(config, "LOG_DIR", Path("logs"))
    return Path(log_dir)


def _audit_path() -> Path:
    return _audit_dir() / "erasure_audit.jsonl"


def _chain_path() -> Path:
    return _audit_dir() / _CHAIN_FILE


def _read_chain_head() -> str:
    path = _chain_path()
    if not path.is_file():
        return "0" * 64
    return path.read_text(encoding="utf-8").strip()[:64] or ("0" * 64)


def _write_chain_head(digest: str) -> None:
    path = _chain_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(digest, encoding="utf-8")


def _entry_digest(previous: str, payload: str) -> str:
    material = f"{previous}\n{payload}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def rotate_erasure_audit_log(*, max_bytes: int = _DEFAULT_MAX_BYTES) -> bool:
    path = _audit_path()
    if not path.is_file() or path.stat().st_size <= max_bytes:
        return False
    rotated = path.with_suffix(".jsonl.1")
    if rotated.is_file():
        rotated.unlink()
    path.rename(rotated)
    log.info("[erasure] audit log rotated path=%s", path)
    return True


def _maybe_rotate() -> None:
    global _last_rotation_check
    now = time.monotonic()
    if now - _last_rotation_check < _ROTATION_CHECK_INTERVAL_S:
        return
    with _rotation_lock:
        if now - _last_rotation_check < _ROTATION_CHECK_INTERVAL_S:
            return
        _last_rotation_check = now
    rotate_erasure_audit_log()


def log_erasure_event(
    *,
    org_id: str | None,
    project_id: str | None,
    source: str,
    deleted_chunks: int,
    actor: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    if not _audit_enabled():
        return
    _maybe_rotate()
    entry: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "event": "data_erasure",
        "org_id": org_id or "",
        "project_id": project_id or "",
        "source": source,
        "deleted_chunks": int(deleted_chunks),
        "actor": actor or "",
    }
    if extra:
        entry["extra"] = extra
    serialized = json.dumps(entry, sort_keys=True, separators=(",", ":"))
    previous = _read_chain_head()
    digest = _entry_digest(previous, serialized)
    entry["prev_hash"] = previous
    entry["entry_hash"] = digest
    line = json.dumps(entry, sort_keys=True)
    path = _audit_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        _write_chain_head(digest)
    except OSError as exc:
        log.error("[erasure] audit write failed: %s", exc)
        return
    log.info(
        "[erasure] org=%s project=%s source=%s chunks=%d",
        org_id or "",
        project_id or "",
        source,
        int(deleted_chunks),
    )
