"""Personal (per-user) org-scoped API keys for MCP self-service."""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Any

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.security.api_key_hash import hash_api_key_secret
from local_rag.security.org_roles import API_KEY_ROLE_MEMBER
from local_rag.security.postgres_api_keys import (
    _write_audit_log,
    revoke_api_key_by_id,
    rotate_api_key_by_id,
)


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("DATABASE_URL not configured for personal API keys.")


def api_key_owned_by_user(key_id: int, user_id: str, org_id: str) -> bool:
    uid = (user_id or "").strip()
    oid = (org_id or "").strip()
    if not uid or not oid:
        return False
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT 1
            FROM api_keys k
            INNER JOIN api_key_orgs ako ON ako.key_id = k.id
            WHERE k.id = %s
              AND k.user_id = %s::uuid
              AND ako.org_id = %s
              AND k.org_scope_wildcard = false
              AND k.revoked_at IS NULL
            LIMIT 1
            """,
            (int(key_id), uid, oid),
        ).fetchone()
    return row is not None


def list_user_org_api_key_rows(user_id: str, org_id: str) -> list[dict[str, Any]]:
    uid = (user_id or "").strip()
    oid = (org_id or "").strip()
    if not uid or not oid:
        return []
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT
                k.id,
                k.label,
                k.created_at,
                k.expires_at,
                k.last_used_at,
                k.revoked_at,
                ako.role
            FROM api_keys k
            INNER JOIN api_key_orgs ako ON ako.key_id = k.id
            WHERE k.user_id = %s::uuid
              AND ako.org_id = %s
              AND k.org_scope_wildcard = false
            ORDER BY k.created_at DESC
            """,
            (uid, oid),
        ).fetchall()
    results: list[dict[str, Any]] = []
    for row in rows:
        results.append(
            {
                "id": row[0],
                "label": row[1],
                "role": row[6],
                "created_at": row[2].isoformat() if row[2] else None,
                "expires_at": row[3].isoformat() if row[3] else None,
                "last_used_at": row[4].isoformat() if row[4] else None,
                "revoked_at": row[5].isoformat() if row[5] else None,
            }
        )
    return results


def insert_user_org_api_key(
    org_id: str,
    *,
    user_id: str,
    label: str | None = None,
    expires_at: datetime | None = None,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> tuple[int, str, str]:
    from local_rag.db.organization_store import sync_api_key_orgs

    oid = (org_id or "").strip()
    uid = (user_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    if not uid:
        raise ValueError("user_id is required")
    _require_postgres()
    key_secret = secrets.token_urlsafe(32)
    key_hash = hash_api_key_secret(key_secret)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            INSERT INTO api_keys (key_hash, org_scope_wildcard, label, expires_at, user_id)
            VALUES (%s, false, %s, %s, %s::uuid)
            RETURNING id
            """,
            (key_hash, label, expires_at, uid),
        ).fetchone()
        key_id = int(row[0])
        sync_api_key_orgs(
            conn,
            key_id,
            [oid],
            wildcard=False,
            org_roles={oid: API_KEY_ROLE_MEMBER},
        )
        _write_audit_log(
            conn,
            key_id=key_id,
            action="created",
            actor_user_id=actor_user_id or uid,
            actor_ip=actor_ip,
        )
        _write_audit_log(
            conn,
            key_id=key_id,
            action="grant_org",
            actor_user_id=actor_user_id or uid,
            actor_ip=actor_ip,
            org_id=oid,
        )
        conn.commit()
    return key_id, key_secret, key_hash


def revoke_user_org_api_key_by_id(
    key_id: int,
    user_id: str,
    org_id: str,
    *,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> bool:
    if not api_key_owned_by_user(key_id, user_id, org_id):
        return False
    return revoke_api_key_by_id(key_id, actor_user_id=actor_user_id, actor_ip=actor_ip)


def rotate_user_org_api_key_by_id(
    key_id: int,
    user_id: str,
    org_id: str,
    *,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> tuple[int, str, str] | None:
    if not api_key_owned_by_user(key_id, user_id, org_id):
        return None
    rotated = rotate_api_key_by_id(key_id, actor_user_id=actor_user_id, actor_ip=actor_ip)
    if rotated is None:
        return None
    new_id, new_secret, new_hash = rotated
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            "UPDATE api_keys SET user_id = %s::uuid WHERE id = %s",
            (user_id, new_id),
        )
        conn.commit()
    return new_id, new_secret, new_hash


def revoke_personal_api_keys_for_user_org(
    user_id: str,
    org_id: str,
    *,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> int:
    uid = (user_id or "").strip()
    oid = (org_id or "").strip()
    if not uid or not oid:
        return 0
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT k.id
            FROM api_keys k
            INNER JOIN api_key_orgs ako ON ako.key_id = k.id
            WHERE k.user_id = %s::uuid
              AND ako.org_id = %s
              AND k.revoked_at IS NULL
            """,
            (uid, oid),
        ).fetchall()
        revoked = 0
        for (kid,) in rows:
            cur = conn.execute(
                "UPDATE api_keys SET revoked_at = NOW() WHERE id = %s AND revoked_at IS NULL",
                (int(kid),),
            )
            if cur.rowcount:
                revoked += 1
                _write_audit_log(
                    conn,
                    key_id=int(kid),
                    action="revoked",
                    actor_user_id=actor_user_id,
                    actor_ip=actor_ip,
                    org_id=oid,
                )
        conn.commit()
    return revoked


def get_or_create_active_personal_key(
    org_id: str,
    *,
    user_id: str,
    label: str | None = None,
) -> tuple[int, str | None, bool]:
    rows = list_user_org_api_key_rows(user_id, org_id)
    for row in rows:
        if row.get("revoked_at") is None:
            return int(row["id"]), None, False
    key_id, secret, _key_hash = insert_user_org_api_key(
        org_id,
        user_id=user_id,
        label=label or "MCP personal key",
        actor_user_id=user_id,
    )
    return key_id, secret, True
