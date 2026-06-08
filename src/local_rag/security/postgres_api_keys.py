"""Postgres-backed API key registry (hashed secrets)."""

from __future__ import annotations

import json
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.runtime.security_flags import get_runtime_security_flags
from local_rag.security.api_key_hash import hash_api_key_secret

_PRODUCTION_PROFILES = frozenset({"prod", "production", "staging"})


def _parse_org_scope(payload: Any) -> frozenset[str]:
    if payload == "*" or payload == ["*"]:
        return frozenset({"*"})
    if isinstance(payload, list):
        return frozenset(str(x).strip() for x in payload if str(x).strip())
    return frozenset()


def _active_key_predicate() -> str:
    return """
        revoked_at IS NULL
        AND (expires_at IS NULL OR expires_at > NOW())
        AND (rotation_grace_until IS NULL OR rotation_grace_until > NOW())
    """


def load_postgres_api_keys() -> dict[str, frozenset[str]]:
    if not is_postgres_store_enabled():
        return {}
    try:
        registry: dict[str, frozenset[str]] = {}
        with get_postgres_connection() as conn:
            ensure_schema(conn)
            rows = conn.execute(
                f"""
                SELECT key_hash, org_scope
                FROM api_keys
                WHERE {_active_key_predicate()}
                """
            ).fetchall()
            for key_hash, org_scope in rows:
                payload = org_scope
                if isinstance(payload, str):
                    payload = json.loads(payload)
                registry[str(key_hash)] = _parse_org_scope(payload)
        return registry
    except Exception:
        return {}


def _require_expiry_in_production(expires_at: datetime | None) -> None:
    profile = get_runtime_security_flags().profile_name
    if profile in _PRODUCTION_PROFILES and expires_at is None:
        raise ValueError("expires_at is required when CONFIG_PROFILE is production or staging.")


def insert_api_key(
    key_secret: str,
    org_scope: list[str] | str,
    *,
    label: str | None = None,
    expires_at: datetime | None = None,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> tuple[int, str]:
    _require_expiry_in_production(expires_at)
    scope_payload: Any = org_scope if org_scope != "*" else "*"
    key_hash = hash_api_key_secret(key_secret)
    with get_postgres_connection() as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            INSERT INTO api_keys (key_hash, org_scope, label, expires_at)
            VALUES (%s, %s::jsonb, %s, %s)
            ON CONFLICT (key_hash) DO UPDATE
            SET org_scope = EXCLUDED.org_scope,
                label = EXCLUDED.label,
                expires_at = EXCLUDED.expires_at,
                revoked_at = NULL,
                rotation_grace_until = NULL
            RETURNING id
            """,
            (key_hash, json.dumps(scope_payload), label, expires_at),
        ).fetchone()
        key_id = int(row[0])
        _write_audit_log(
            conn,
            key_id=key_id,
            action="created",
            actor_user_id=actor_user_id,
            actor_ip=actor_ip,
        )
        conn.commit()
    return key_id, key_hash


def revoke_api_key_by_id(
    key_id: int,
    *,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> bool:
    with get_postgres_connection() as conn:
        ensure_schema(conn)
        cur = conn.execute(
            """
            UPDATE api_keys
            SET revoked_at = NOW()
            WHERE id = %s AND revoked_at IS NULL
            """,
            (key_id,),
        )
        if cur.rowcount == 0:
            conn.commit()
            return False
        _write_audit_log(
            conn,
            key_id=key_id,
            action="revoked",
            actor_user_id=actor_user_id,
            actor_ip=actor_ip,
        )
        conn.commit()
        return True


def rotate_api_key_by_id(
    key_id: int,
    *,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> tuple[int, str, str] | None:
    grace_minutes = _rotation_grace_minutes()
    new_secret = secrets.token_urlsafe(32)
    new_hash = hash_api_key_secret(new_secret)
    with get_postgres_connection() as conn:
        ensure_schema(conn)
        old = conn.execute(
            "SELECT org_scope, label, expires_at FROM api_keys WHERE id = %s AND revoked_at IS NULL",
            (key_id,),
        ).fetchone()
        if old is None:
            conn.commit()
            return None
        org_scope, label, expires_at = old
        conn.execute(
            """
            UPDATE api_keys
            SET rotation_grace_until = %s
            WHERE id = %s
            """,
            (datetime.now(UTC) + timedelta(minutes=grace_minutes), key_id),
        )
        row = conn.execute(
            """
            INSERT INTO api_keys (key_hash, org_scope, label, expires_at)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (new_hash, org_scope, label, expires_at),
        ).fetchone()
        new_id = int(row[0])
        _write_audit_log(
            conn,
            key_id=key_id,
            action="rotated",
            actor_user_id=actor_user_id,
            actor_ip=actor_ip,
        )
        _write_audit_log(
            conn,
            key_id=new_id,
            action="created",
            actor_user_id=actor_user_id,
            actor_ip=actor_ip,
        )
        conn.commit()
    return new_id, new_secret, new_hash


def touch_api_key_last_used(key_hash: str) -> None:
    if not is_postgres_store_enabled():
        return
    try:
        with get_postgres_connection() as conn:
            ensure_schema(conn)
            conn.execute(
                "UPDATE api_keys SET last_used_at = NOW() WHERE key_hash = %s",
                (key_hash,),
            )
            conn.commit()
    except Exception:
        return


def list_api_key_rows() -> list[dict[str, Any]]:
    with get_postgres_connection() as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT id, org_scope, label, created_at, expires_at, last_used_at, revoked_at
            FROM api_keys
            ORDER BY created_at DESC
            """
        ).fetchall()
    return [
        {
            "id": row[0],
            "org_scope": row[1],
            "label": row[2],
            "created_at": row[3].isoformat() if row[3] else None,
            "expires_at": row[4].isoformat() if row[4] else None,
            "last_used_at": row[5].isoformat() if row[5] else None,
            "revoked_at": row[6].isoformat() if row[6] else None,
        }
        for row in rows
    ]


def _rotation_grace_minutes() -> int:
    raw = os.getenv("ROTATION_GRACE_MINUTES", "60").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 60


def _write_audit_log(
    conn: Any,
    *,
    key_id: int,
    action: str,
    actor_user_id: str | None,
    actor_ip: str | None,
) -> None:
    conn.execute(
        """
        INSERT INTO api_key_audit_log (key_id, action, actor_user_id, actor_ip)
        VALUES (%s, %s, %s, %s)
        """,
        (key_id, action, actor_user_id, actor_ip),
    )
