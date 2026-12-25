"""Active session listing, single-session revocation, and account email updates."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from local_rag.db import postgres as pg_db
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.logger import log
from local_rag.security.api_key_hash import hash_api_key_secret
from local_rag.security.user_scope_cache import invalidate_user_scope_cache
from local_rag.security.user_store import User, get_user_by_id


@dataclass(frozen=True)
class SessionRecord:
    id: str
    user_id: str
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime
    user_agent: str | None
    ip_address: str | None
    is_current: bool = False


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres and DATABASE_URL are required for sessions.")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def record_refresh_token_metadata(
    token_id: str,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> None:
    """Attach device/IP metadata to a newly issued refresh token (best-effort)."""
    if not token_id or not is_postgres_store_enabled() or pg_db._pool is None:
        return
    ua = (user_agent or "").strip()[:512] or None
    ip = (ip_address or "").strip()[:128] or None
    try:
        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            conn.execute(
                """
                UPDATE refresh_tokens
                SET user_agent = %s,
                    ip_address = %s,
                    last_used_at = now()
                WHERE id = %s
                """,
                (ua, ip, token_id),
            )
            conn.commit()
    except Exception as exc:
        log.debug("[sessions] Skipping metadata update token_id=%s err=%s", token_id, exc)


def list_active_sessions(
    user_id: str,
    *,
    current_refresh_token: str | None = None,
) -> list[SessionRecord]:
    """Return all non-revoked, non-expired refresh token sessions for user_id."""
    _require_postgres()
    current_hash = hash_api_key_secret(current_refresh_token) if current_refresh_token else None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT id, user_id, token_hash, created_at, expires_at, last_used_at, user_agent, ip_address
            FROM refresh_tokens
            WHERE user_id = %s
              AND revoked_at IS NULL
              AND expires_at > now()
            ORDER BY last_used_at DESC, created_at DESC
            """,
            (user_id,),
        ).fetchall()
    sessions: list[SessionRecord] = []
    for row in rows:
        sessions.append(
            SessionRecord(
                id=str(row[0]),
                user_id=str(row[1]),
                created_at=_as_utc(row[3]),
                expires_at=_as_utc(row[4]),
                last_used_at=_as_utc(row[5]) if row[5] is not None else _as_utc(row[3]),
                user_agent=str(row[6]) if row[6] else None,
                ip_address=str(row[7]) if row[7] else None,
                is_current=bool(current_hash and str(row[2]) == current_hash),
            )
        )
    return sessions


def revoke_user_session(user_id: str, session_id: str) -> bool:
    """Revoke one active refresh token belonging to user_id."""
    _require_postgres()
    sid = (session_id or "").strip()
    if not sid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            """
            UPDATE refresh_tokens
            SET revoked_at = now()
            WHERE id = %s AND user_id = %s AND revoked_at IS NULL
            """,
            (sid, user_id),
        )
        conn.commit()
        return cur.rowcount > 0


def mark_user_email_verified(user_id: str) -> bool:
    """Mark a user's email address as verified."""
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            """
            UPDATE users
            SET email_verified = true
            WHERE id = %s
            """,
            (user_id,),
        )
        conn.commit()
    if cur.rowcount > 0:
        invalidate_user_scope_cache(user_id)
        return True
    return False


def update_user_email(user_id: str, new_email: str) -> User:
    """Update a user's email, mark verified, bump token_version, and revoke all sessions."""
    _require_postgres()
    normalized = (new_email or "").strip().lower()
    if not normalized or "@" not in normalized:
        raise ValueError("A valid email address is required.")
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        existing = conn.execute(
            "SELECT id FROM users WHERE email = %s AND id <> %s",
            (normalized, user_id),
        ).fetchone()
        if existing is not None:
            raise ValueError("That email address is already in use.")
        cur = conn.execute(
            """
            UPDATE users
            SET email = %s,
                email_verified = true,
                token_version = token_version + 1
            WHERE id = %s
            """,
            (normalized, user_id),
        )
        if cur.rowcount == 0:
            conn.commit()
            raise RuntimeError(f"User not found: {user_id}")
        conn.execute(
            """
            UPDATE refresh_tokens
            SET revoked_at = now()
            WHERE user_id = %s AND revoked_at IS NULL
            """,
            (user_id,),
        )
        conn.commit()
    invalidate_user_scope_cache(user_id)
    updated = get_user_by_id(user_id)
    if updated is None:
        raise RuntimeError(f"User not found after email update: {user_id}")
    log.info("[auth] Email updated user_id=%s", user_id)
    return updated
