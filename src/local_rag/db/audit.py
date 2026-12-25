"""Async data-plane audit log (search, ingest, delete, login, logout)."""

from __future__ import annotations

import hashlib
import json
import queue
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from local_rag.logger import log
from local_rag.org.context import get_active_org_id
from local_rag.security.request_principal import principal_id

_PLATFORM_ORG_ID = "platform"

_audit_queue: queue.SimpleQueue[AuditEntry | None] = queue.SimpleQueue()
_worker_started = False
_worker_lock = threading.Lock()


@dataclass(frozen=True)
class AuditEntry:
    org_id: str
    action: str
    user_id: str | None = None
    api_key_id: int | None = None
    actor_ip: str | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    metadata: dict[str, Any] | None = None


def query_text_hash(text: str) -> str:
    """SHA-256 of query text for correlation without storing raw PII."""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def audit_log(
    *,
    action: str,
    org_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    user_id: str | None = None,
    api_key_id: int | None = None,
    actor_ip: str | None = None,
) -> None:
    """Enqueue a data-plane audit event (fire-and-forget; never blocks the request path)."""
    resolved_org = (org_id or get_active_org_id() or "").strip()
    if not resolved_org:
        return
    resolved_user = user_id if user_id is not None else principal_id()
    _ensure_worker()
    _audit_queue.put(
        AuditEntry(
            org_id=resolved_org,
            action=action,
            user_id=resolved_user,
            api_key_id=api_key_id,
            actor_ip=actor_ip,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata=metadata or {},
        )
    )


def audit_login(
    *,
    user_id: str,
    org_id: str,
    actor_ip: str | None = None,
) -> None:
    audit_log(
        action="login",
        org_id=org_id,
        user_id=user_id,
        actor_ip=actor_ip,
        resource_type="session",
        resource_id=user_id,
    )


def audit_logout(
    *,
    user_id: str,
    org_id: str,
    actor_ip: str | None = None,
) -> None:
    audit_log(
        action="logout",
        org_id=org_id,
        user_id=user_id,
        actor_ip=actor_ip,
        resource_type="session",
        resource_id=user_id,
    )


def platform_org_id() -> str:
    return _PLATFORM_ORG_ID


def query_data_audit_log(
    *,
    org_id: str | None = None,
    user_id: str | None = None,
    action: str | None = None,
    from_time: datetime | None = None,
    to_time: datetime | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    from local_rag.db.postgres import get_postgres_connection, is_postgres_store_enabled

    if not is_postgres_store_enabled():
        return []
    clauses: list[str] = []
    params: list[Any] = []
    if org_id:
        clauses.append("org_id = %s")
        params.append(org_id)
    if user_id:
        clauses.append("user_id = %s::uuid")
        params.append(user_id)
    if action:
        clauses.append("action = %s")
        params.append(action)
    if from_time is not None:
        clauses.append("event_time >= %s")
        params.append(from_time)
    if to_time is not None:
        clauses.append("event_time <= %s")
        params.append(to_time)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    sql = f"""
        SELECT id, event_time, org_id, user_id, api_key_id, actor_ip::text,
               action, resource_type, resource_id, metadata
        FROM data_audit_log
        {where_sql}
        ORDER BY event_time DESC
        LIMIT %s
    """
    with get_postgres_connection(bypass_rls=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            rows = cur.fetchall()
    return [
        {
            "id": row[0],
            "event_time": row[1].isoformat() if row[1] is not None else None,
            "org_id": row[2],
            "user_id": str(row[3]) if row[3] is not None else None,
            "api_key_id": row[4],
            "actor_ip": row[5],
            "action": row[6],
            "resource_type": row[7],
            "resource_id": row[8],
            "metadata": row[9] if isinstance(row[9], dict) else {},
        }
        for row in rows
    ]


def shutdown_audit_worker() -> None:
    """Drain pending audit writes on application shutdown."""
    global _worker_started
    with _worker_lock:
        if not _worker_started:
            return
        _worker_started = False
    _audit_queue.put(None)
    deadline = threading.current_thread()
    _ = deadline  # worker is daemon; best-effort drain via sentinel only


def _ensure_worker() -> None:
    global _worker_started
    with _worker_lock:
        if _worker_started:
            return
        thread = threading.Thread(target=_worker_loop, name="data-audit-writer", daemon=True)
        thread.start()
        _worker_started = True


def _worker_loop() -> None:
    while True:
        entry = _audit_queue.get()
        if entry is None:
            break
        try:
            _write_entry(entry)
        except Exception:
            log.exception("data audit write failed action=%s org=%s", entry.action, entry.org_id)


def _write_entry(entry: AuditEntry) -> None:
    from local_rag.db.postgres import get_postgres_connection, is_postgres_store_enabled

    if not is_postgres_store_enabled():
        return
    meta_json = json.dumps(entry.metadata or {})
    with get_postgres_connection(bypass_rls=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO data_audit_log (
                    org_id, user_id, api_key_id, actor_ip,
                    action, resource_type, resource_id, metadata
                ) VALUES (
                    %s, %s::uuid, %s, %s::inet,
                    %s, %s, %s, %s::jsonb
                )
                """,
                (
                    entry.org_id,
                    entry.user_id,
                    entry.api_key_id,
                    entry.actor_ip,
                    entry.action,
                    entry.resource_type,
                    entry.resource_id,
                    meta_json,
                ),
            )
        conn.commit()
def audit_auth_event(
    *,
    action: str,
    user_id: str | None = None,
    org_id: str | None = None,
    actor_ip: str | None = None,
    resource_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Record a structured auth lifecycle audit event (signup, reset, MFA, social, session, lockout)."""
    audit_log(
        action=action,
        org_id=org_id or _PLATFORM_ORG_ID,
        user_id=user_id,
        actor_ip=actor_ip,
        resource_type="auth",
        resource_id=resource_id or user_id,
        metadata=metadata,
    )
