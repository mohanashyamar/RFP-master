"""Postgres-backed user identity store."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.security.api_key_hash import hash_api_key_secret
from local_rag.security.password import hash_password
from local_rag.security.user_scope_cache import invalidate_user_scope_cache


@dataclass(frozen=True)
class User:
    id: str
    email: str
    display_name: str | None
    is_active: bool
    is_platform_admin: bool
    token_version: int
    password_hash: str
    must_change_password: bool = False


@dataclass(frozen=True)
class RefreshTokenRecord:
    id: str
    user_id: str
    expires_at: datetime
    revoked_at: datetime | None


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _row_to_user(row: tuple) -> User:
    must_change = bool(row[7]) if len(row) > 7 else False
    return User(
        id=str(row[0]),
        email=str(row[1]),
        display_name=row[2],
        is_active=bool(row[3]),
        is_platform_admin=bool(row[4]),
        token_version=int(row[5]),
        password_hash=str(row[6]),
        must_change_password=must_change,
    )


_USER_COLUMNS = (
    "id, email, display_name, is_active, is_platform_admin, "
    "token_version, password_hash, must_change_password"
)


def refresh_expire_days() -> int:
    raw = os.getenv("JWT_REFRESH_EXPIRE_DAYS", "7").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 7


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres and DATABASE_URL are required for user identity.")


def create_user(
    email: str,
    plain_password: str,
    *,
    display_name: str | None = None,
    is_platform_admin: bool = False,
    org_ids: list[str] | None = None,
    must_change_password: bool = False,
) -> User:
    _require_postgres()
    normalized = _normalize_email(email)
    password_hashed = hash_password(plain_password)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            INSERT INTO users (
                email, password_hash, display_name, is_platform_admin, must_change_password
            )
            VALUES (%s, %s, %s, %s, %s)
            RETURNING {_USER_COLUMNS}
            """,
            (normalized, password_hashed, display_name, is_platform_admin, must_change_password),
        ).fetchone()
        if row is None:
            raise RuntimeError("Failed to create user.")
        user = _row_to_user(row)
        if org_ids:
            set_user_org_grants(user.id, org_ids, conn=conn)
        conn.commit()
    return user


def get_user_by_email(email: str) -> User | None:
    _require_postgres()
    normalized = _normalize_email(email)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            SELECT {_USER_COLUMNS}
            FROM users
            WHERE email = %s
            """,
            (normalized,),
        ).fetchone()
    if row is None:
        return None
    return _row_to_user(row)


def get_user_by_id(user_id: str) -> User | None:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            SELECT {_USER_COLUMNS}
            FROM users
            WHERE id = %s
            """,
            (user_id,),
        ).fetchone()
    if row is None:
        return None
    return _row_to_user(row)


def get_user_org_grants(user_id: str) -> list[str]:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            "SELECT org_id FROM user_org_grants WHERE user_id = %s ORDER BY org_id",
            (user_id,),
        ).fetchall()
    return [str(row[0]) for row in rows]


def set_user_org_grants(
    user_id: str,
    org_ids: list[str],
    *,
    conn: object | None = None,
) -> None:
    _require_postgres()
    cleaned = sorted({str(oid).strip() for oid in org_ids if str(oid).strip()})

    def _apply(connection: object) -> None:
        ensure_schema(connection)
        from local_rag.db.organization_store import ensure_organization

        for org_id in cleaned:
            ensure_organization(org_id)
        connection.execute("DELETE FROM user_org_grants WHERE user_id = %s", (user_id,))
        for org_id in cleaned:
            connection.execute(
                "INSERT INTO user_org_grants (user_id, org_id) VALUES (%s, %s)",
                (user_id, org_id),
            )

    if conn is not None:
        _apply(conn)
        invalidate_user_scope_cache(user_id)
        return
    with get_postgres_connection(bypass_rls=True) as connection:
        _apply(connection)
        connection.commit()
    invalidate_user_scope_cache(user_id)


def change_user_password(user_id: str, new_plain_password: str) -> User:
    """Set a new password and clear ``must_change_password``."""
    _require_postgres()
    password_hashed = hash_password(new_plain_password)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            UPDATE users
            SET password_hash = %s,
                must_change_password = false,
                token_version = token_version + 1
            WHERE id = %s
            RETURNING {_USER_COLUMNS}
            """,
            (password_hashed, user_id),
        ).fetchone()
        conn.commit()
    if row is None:
        raise RuntimeError(f"User not found: {user_id}")
    invalidate_user_scope_cache(user_id)
    return _row_to_user(row)


def bump_token_version(user_id: str) -> int:
    """Invalidate outstanding access tokens by incrementing ``token_version``."""
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE users
            SET token_version = token_version + 1
            WHERE id = %s
            RETURNING token_version
            """,
            (user_id,),
        ).fetchone()
        conn.commit()
    if row is None:
        raise RuntimeError(f"User not found: {user_id}")
    invalidate_user_scope_cache(user_id)
    return int(row[0])


def deactivate_user(user_id: str) -> None:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute("UPDATE users SET is_active = false WHERE id = %s", (user_id,))
        conn.commit()
    bump_token_version(user_id)


def issue_refresh_token(user_id: str) -> tuple[str, RefreshTokenRecord]:
    """Persist hashed refresh token; return ``(plaintext, record)`` once."""
    _require_postgres()
    plaintext = secrets.token_urlsafe(48)
    token_hash = hash_api_key_secret(plaintext)
    expires_at = datetime.now(UTC) + timedelta(days=refresh_expire_days())
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            INSERT INTO refresh_tokens (user_id, token_hash, expires_at)
            VALUES (%s, %s, %s)
            RETURNING id, user_id, expires_at, revoked_at
            """,
            (user_id, token_hash, expires_at),
        ).fetchone()
        conn.commit()
    if row is None:
        raise RuntimeError("Failed to issue refresh token.")
    record = RefreshTokenRecord(
        id=str(row[0]),
        user_id=str(row[1]),
        expires_at=row[2],
        revoked_at=row[3],
    )
    return plaintext, record


def get_refresh_token_by_plaintext(plaintext: str) -> RefreshTokenRecord | None:
    _require_postgres()
    token_hash = hash_api_key_secret(plaintext)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT id, user_id, expires_at, revoked_at
            FROM refresh_tokens
            WHERE token_hash = %s
            """,
            (token_hash,),
        ).fetchone()
    if row is None:
        return None
    return RefreshTokenRecord(
        id=str(row[0]),
        user_id=str(row[1]),
        expires_at=row[2],
        revoked_at=row[3],
    )


def revoke_refresh_token(plaintext: str) -> bool:
    _require_postgres()
    token_hash = hash_api_key_secret(plaintext)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            """
            UPDATE refresh_tokens
            SET revoked_at = NOW()
            WHERE token_hash = %s AND revoked_at IS NULL
            """,
            (token_hash,),
        )
        conn.commit()
        return cur.rowcount > 0
