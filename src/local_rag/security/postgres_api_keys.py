"""Postgres-backed API key registry (hashed secrets)."""

from __future__ import annotations

import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.logger import log
from local_rag.runtime.security_flags import get_runtime_security_flags
from local_rag.security.api_key_hash import hash_api_key_secret

_PRODUCTION_PROFILES = frozenset({"prod", "production", "staging"})


def _normalize_org_scope(org_scope: list[str] | str) -> tuple[bool, list[str]]:
    if org_scope == "*" or org_scope == ["*"]:
        return True, []
    if isinstance(org_scope, str):
        value = org_scope.strip()
        return False, [value] if value and value != "*" else []
    org_ids = [str(x).strip() for x in org_scope if str(x).strip() and str(x).strip() != "*"]
    return False, org_ids


def _scope_from_parts(*, wildcard: bool, org_ids: list[str]) -> frozenset[str]:
    if wildcard:
        return frozenset({"*"})
    return frozenset(org_ids)


def _active_key_predicate() -> str:
    return """
        k.revoked_at IS NULL
        AND (k.expires_at IS NULL OR k.expires_at > NOW())
        AND (k.rotation_grace_until IS NULL OR k.rotation_grace_until > NOW())
        AND (k.user_id IS NULL OR u.is_active = true)
    """


def _load_registry_rows(conn: Any) -> dict[str, frozenset[str]]:
    rows = conn.execute(
        f"""
        SELECT
            k.key_hash,
            k.org_scope_wildcard,
            COALESCE(array_agg(ako.org_id) FILTER (WHERE ako.org_id IS NOT NULL), '{{}}') AS org_ids
        FROM api_keys k
        LEFT JOIN users u ON u.id = k.user_id
        LEFT JOIN api_key_orgs ako ON ako.key_id = k.id
        WHERE {_active_key_predicate()}
        GROUP BY k.id, k.key_hash, k.org_scope_wildcard
        """
    ).fetchall()
    registry: dict[str, frozenset[str]] = {}
    for key_hash, wildcard, org_ids in rows:
        ids = [str(value) for value in (org_ids or []) if str(value).strip()]
        registry[str(key_hash)] = _scope_from_parts(wildcard=bool(wildcard), org_ids=ids)
    return registry


def _load_role_maps_rows(conn: Any) -> dict[str, dict[str, str]]:
    from local_rag.security.org_roles import normalize_api_key_role

    rows = conn.execute(
        f"""
        SELECT k.key_hash, ako.org_id, ako.role
        FROM api_keys k
        LEFT JOIN users u ON u.id = k.user_id
        INNER JOIN api_key_orgs ako ON ako.key_id = k.id
        WHERE {_active_key_predicate()}
        ORDER BY k.key_hash, ako.org_id
        """
    ).fetchall()
    role_maps: dict[str, dict[str, str]] = {}
    for key_hash, org_id, role in rows:
        key = str(key_hash)
        oid = str(org_id).strip()
        if not oid:
            continue
        role_maps.setdefault(key, {})[oid] = normalize_api_key_role(str(role))
    return role_maps


def load_postgres_api_key_registries() -> tuple[dict[str, frozenset[str]], dict[str, dict[str, str]]]:
    if not is_postgres_store_enabled():
        return {}, {}
    try:
        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            return _load_registry_rows(conn), _load_role_maps_rows(conn)
    except Exception as exc:
        log.error("[security] Postgres API key load failed — all API keys unavailable: %s", exc)
        return {}, {}


def load_postgres_api_keys() -> dict[str, frozenset[str]]:
    registry, _roles = load_postgres_api_key_registries()
    return registry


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
    org_roles: dict[str, str] | None = None,
) -> tuple[int, str]:
    _require_expiry_in_production(expires_at)
    wildcard, org_ids = _normalize_org_scope(org_scope)
    key_hash = hash_api_key_secret(key_secret)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            INSERT INTO api_keys (key_hash, org_scope_wildcard, label, expires_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (key_hash) DO UPDATE
            SET org_scope_wildcard = EXCLUDED.org_scope_wildcard,
                label = EXCLUDED.label,
                expires_at = EXCLUDED.expires_at,
                revoked_at = NULL,
                rotation_grace_until = NULL
            RETURNING id
            """,
            (key_hash, wildcard, label, expires_at),
        ).fetchone()
        key_id = int(row[0])
        from local_rag.db.organization_store import sync_api_key_orgs

        sync_api_key_orgs(conn, key_id, org_ids, wildcard=wildcard, org_roles=org_roles)
        _write_audit_log(
            conn,
            key_id=key_id,
            action="created",
            actor_user_id=actor_user_id,
            actor_ip=actor_ip,
        )
        for org_id in org_ids:
            _write_audit_log(
                conn,
                key_id=key_id,
                action="grant_org",
                actor_user_id=actor_user_id,
                actor_ip=actor_ip,
                org_id=org_id,
            )
        conn.commit()
    log.info(
        "[security] API key lifecycle action=created key_id=%d org_count=%d actor=%s",
        key_id,
        len(org_ids),
        actor_user_id or "system",
    )
    return key_id, key_hash


def revoke_api_key_by_id(
    key_id: int,
    *,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> bool:
    with get_postgres_connection(bypass_rls=True) as conn:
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
        log.info(
            "[security] API key lifecycle action=revoked key_id=%d actor=%s",
            key_id,
            actor_user_id or "system",
        )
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
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        old = conn.execute(
            """
            SELECT org_scope_wildcard, label, expires_at
            FROM api_keys
            WHERE id = %s AND revoked_at IS NULL
            """,
            (key_id,),
        ).fetchone()
        if old is None:
            conn.commit()
            return None
        wildcard, label, expires_at = old
        org_rows = conn.execute(
            "SELECT org_id, role FROM api_key_orgs WHERE key_id = %s ORDER BY org_id",
            (key_id,),
        ).fetchall()
        org_ids = [str(row[0]) for row in org_rows]
        org_roles = {str(row[0]): str(row[1]) for row in org_rows}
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
            INSERT INTO api_keys (key_hash, org_scope_wildcard, label, expires_at)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (new_hash, wildcard, label, expires_at),
        ).fetchone()
        new_id = int(row[0])
        from local_rag.db.organization_store import sync_api_key_orgs

        sync_api_key_orgs(conn, new_id, org_ids, wildcard=bool(wildcard), org_roles=org_roles)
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
        for org_id in org_ids:
            _write_audit_log(
                conn,
                key_id=new_id,
                action="grant_org",
                actor_user_id=actor_user_id,
                actor_ip=actor_ip,
                org_id=org_id,
            )
        conn.commit()
    log.info(
        "[security] API key lifecycle action=rotated old_key_id=%d new_key_id=%d actor=%s",
        key_id,
        new_id,
        actor_user_id or "system",
    )
    return new_id, new_secret, new_hash


def touch_api_key_last_used(key_hash: str) -> None:
    if not is_postgres_store_enabled():
        return
    try:
        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            conn.execute(
                "UPDATE api_keys SET last_used_at = NOW() WHERE key_hash = %s",
                (key_hash,),
            )
            conn.commit()
    except Exception as exc:
        log.warning("[security] Failed to update api_key last_used: %s", exc)
        return


def revoke_api_keys_for_org(
    org_id: str,
    *,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> int:
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT DISTINCT k.id
            FROM api_keys k
            INNER JOIN api_key_orgs ako ON ako.key_id = k.id
            WHERE k.revoked_at IS NULL
              AND ako.org_id = %s
            """,
            (org_id,),
        ).fetchall()
        revoked = 0
        for (key_id,) in rows:
            cur = conn.execute(
                """
                UPDATE api_keys
                SET revoked_at = NOW()
                WHERE id = %s AND revoked_at IS NULL
                """,
                (int(key_id),),
            )
            if cur.rowcount:
                revoked += 1
                _write_audit_log(
                    conn,
                    key_id=int(key_id),
                    action="revoked",
                    actor_user_id=actor_user_id,
                    actor_ip=actor_ip,
                    org_id=org_id,
                )
        conn.commit()
        if revoked:
            log.info(
                "[security] API key lifecycle action=revoked_for_org org=%s count=%d actor=%s",
                org_id,
                revoked,
                actor_user_id or "system",
            )
        return revoked


def list_api_key_rows() -> list[dict[str, Any]]:
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT
                k.id,
                k.org_scope_wildcard,
                COALESCE(array_agg(ako.org_id) FILTER (WHERE ako.org_id IS NOT NULL), '{}') AS org_ids,
                k.label,
                k.created_at,
                k.expires_at,
                k.last_used_at,
                k.revoked_at
            FROM api_keys k
            LEFT JOIN api_key_orgs ako ON ako.key_id = k.id
            GROUP BY k.id, k.org_scope_wildcard, k.label, k.created_at, k.expires_at,
                     k.last_used_at, k.revoked_at
            ORDER BY k.created_at DESC
            """
        ).fetchall()
    results: list[dict[str, Any]] = []
    for row in rows:
        wildcard = bool(row[1])
        org_ids = sorted(str(value) for value in (row[2] or []) if str(value).strip())
        org_scope: list[str] | str = "*" if wildcard else org_ids
        results.append(
            {
                "id": row[0],
                "org_ids": org_ids,
                "org_scope": org_scope,
                "label": row[3],
                "created_at": row[4].isoformat() if row[4] else None,
                "expires_at": row[5].isoformat() if row[5] else None,
                "last_used_at": row[6].isoformat() if row[6] else None,
                "revoked_at": row[7].isoformat() if row[7] else None,
            }
        )
    return results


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
    org_id: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO api_key_audit_log (key_id, action, actor_user_id, actor_ip, org_id)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (key_id, action, actor_user_id, actor_ip, org_id),
    )


def api_key_belongs_to_org(key_id: int, org_id: str) -> bool:
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT 1
            FROM api_keys k
            INNER JOIN api_key_orgs ako ON ako.key_id = k.id
            WHERE k.id = %s
              AND k.org_scope_wildcard = false
              AND ako.org_id = %s
              AND k.revoked_at IS NULL
            LIMIT 1
            """,
            (int(key_id), oid),
        ).fetchone()
    return row is not None


def list_org_api_key_rows(org_id: str) -> list[dict[str, Any]]:
    oid = (org_id or "").strip()
    if not oid:
        return []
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
            WHERE k.org_scope_wildcard = false
              AND ako.org_id = %s
            ORDER BY k.created_at DESC
            """,
            (oid,),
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


def insert_org_api_key(
    key_secret: str,
    org_id: str,
    *,
    role: str = "member",
    label: str | None = None,
    expires_at: datetime | None = None,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> tuple[int, str]:
    from local_rag.security.org_roles import normalize_api_key_role

    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    normalized_role = normalize_api_key_role(role)
    return insert_api_key(
        key_secret,
        [oid],
        label=label,
        expires_at=expires_at,
        actor_user_id=actor_user_id,
        actor_ip=actor_ip,
        org_roles={oid: normalized_role},
    )


def revoke_org_api_key_by_id(
    key_id: int,
    org_id: str,
    *,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> bool:
    if not api_key_belongs_to_org(key_id, org_id):
        return False
    return revoke_api_key_by_id(key_id, actor_user_id=actor_user_id, actor_ip=actor_ip)


def rotate_org_api_key_by_id(
    key_id: int,
    org_id: str,
    *,
    actor_user_id: str | None = None,
    actor_ip: str | None = None,
) -> tuple[int, str, str] | None:
    if not api_key_belongs_to_org(key_id, org_id):
        return None
    return rotate_api_key_by_id(key_id, actor_user_id=actor_user_id, actor_ip=actor_ip)
