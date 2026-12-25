"""Postgres-backed user identity store."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.logger import log
from local_rag.security.api_key_hash import hash_api_key_secret
from local_rag.security.password import hash_password
from local_rag.security.org_roles import USER_ORG_ROLE_MEMBER, normalize_user_org_role
from local_rag.security.user_scope_cache import invalidate_user_scope_cache


@dataclass(frozen=True)
class OrgGrant:
    org_id: str
    role: str = USER_ORG_ROLE_MEMBER


@dataclass(frozen=True)
class User:
    id: str
    email: str
    display_name: str | None
    is_active: bool
    is_platform_admin: bool
    token_version: int
    password_hash: str | None
    must_change_password: bool = False
    password_changed_at: datetime | None = None
    password_login_enabled: bool = True
    email_verified: bool = True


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
    changed_at = row[8] if len(row) > 8 else None
    return User(
        id=str(row[0]),
        email=str(row[1]),
        display_name=row[2],
        is_active=bool(row[3]),
        is_platform_admin=bool(row[4]),
        token_version=int(row[5]),
        password_hash=str(row[6]) if row[6] else None,
        must_change_password=must_change,
        password_changed_at=changed_at,
        password_login_enabled=bool(row[9]) if len(row) > 9 else True,
        email_verified=bool(row[10]) if len(row) > 10 else True,
    )


_USER_COLUMNS = (
    "id, email, display_name, is_active, is_platform_admin, "
    "token_version, password_hash, must_change_password, password_changed_at, "
    "password_login_enabled, email_verified"
)


def refresh_expire_minutes(override_minutes: int | None = None) -> int:
    if override_minutes is not None:
        return max(5, int(override_minutes))
    raw = os.getenv("JWT_REFRESH_EXPIRE_DAYS", "7").strip()
    try:
        return max(5, int(raw) * 24 * 60)
    except ValueError:
        return 7 * 24 * 60


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres and DATABASE_URL are required for user identity.")


def create_user(
    email: str,
    plain_password: str,
    *,
    display_name: str | None = None,
    is_platform_admin: bool = False,
    org_ids: list[OrgGrant] | list[str] | None = None,
    must_change_password: bool = False,
    skip_password_policy: bool = False,
) -> User:
    _require_postgres()
    grant_org_ids = [
        grant.org_id if isinstance(grant, OrgGrant) else str(grant)
        for grant in (org_ids or [])
    ]
    if not skip_password_policy:
        from local_rag.security.org_security_policy import validate_password_for_org_ids

        validate_password_for_org_ids(plain_password, grant_org_ids)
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
    log.info("[auth] User created user_id=%s", user.id)
    return user


def create_user_with_password_hash(
    email: str,
    password_hash: str,
    *,
    display_name: str | None = None,
    email_verified: bool = True,
) -> User:
    """Create a user from a pre-hashed Argon2 password (used after email OTP verification)."""
    _require_postgres()
    normalized = _normalize_email(email)
    verified_at = datetime.now(UTC) if email_verified else None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            INSERT INTO users (
                email, password_hash, display_name, is_platform_admin,
                must_change_password, email_verified, email_verified_at
            )
            VALUES (%s, %s, %s, false, false, %s, %s)
            RETURNING {_USER_COLUMNS}
            """,
            (normalized, password_hash, display_name, email_verified, verified_at),
        ).fetchone()
        if row is None:
            raise RuntimeError("Failed to create user.")
        user = _row_to_user(row)
        conn.commit()
    log.info("[auth] Verified user created user_id=%s", user.id)
    return user


def delete_user_by_id(user_id: str) -> bool:
    """Hard-delete a newly created user during signup rollback."""
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM users WHERE id = %s", (user_id,))
        conn.commit()
        deleted = cur.rowcount > 0
    if deleted:
        invalidate_user_scope_cache(user_id)
    return deleted


def create_user_without_password(
    email: str,
    *,
    display_name: str | None = None,
    org_ids: list[OrgGrant] | list[str] | None = None,
) -> User:
    """Create an SSO-only user. Password login stays disabled until a password is set."""
    _require_postgres()
    normalized = _normalize_email(email)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            INSERT INTO users (
                email, password_hash, display_name, is_platform_admin,
                must_change_password, password_login_enabled
            )
            VALUES (%s, NULL, %s, false, false, false)
            RETURNING {_USER_COLUMNS}
            """,
            (normalized, display_name),
        ).fetchone()
        if row is None:
            raise RuntimeError("Failed to create user.")
        user = _row_to_user(row)
        if org_ids:
            set_user_org_grants(user.id, org_ids, conn=conn)
        conn.commit()
    log.info("[auth] SSO-only user created user_id=%s", user.id)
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


def _normalize_org_grants(grants: list[OrgGrant] | list[str]) -> list[OrgGrant]:
    normalized: list[OrgGrant] = []
    seen: set[str] = set()
    for item in grants:
        if isinstance(item, OrgGrant):
            org_id = item.org_id.strip()
            if not org_id or org_id in seen:
                continue
            seen.add(org_id)
            normalized.append(OrgGrant(org_id=org_id, role=normalize_user_org_role(item.role)))
            continue
        org_id = str(item).strip()
        if not org_id or org_id in seen:
            continue
        seen.add(org_id)
        normalized.append(OrgGrant(org_id=org_id, role=USER_ORG_ROLE_MEMBER))
    return sorted(normalized, key=lambda grant: grant.org_id)


def get_user_org_grants(user_id: str) -> list[OrgGrant]:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            "SELECT org_id, role FROM user_org_grants WHERE user_id = %s ORDER BY org_id",
            (user_id,),
        ).fetchall()
    return [
        OrgGrant(org_id=str(row[0]), role=normalize_user_org_role(str(row[1])))
        for row in rows
    ]


def get_user_org_grant_ids(user_id: str) -> list[str]:
    return [grant.org_id for grant in get_user_org_grants(user_id)]


def list_org_members(org_id: str) -> list[dict[str, str | None]]:
    _require_postgres()
    oid = org_id.strip()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT u.id, u.email, u.display_name, g.role
            FROM user_org_grants g
            INNER JOIN users u ON u.id = g.user_id
            WHERE g.org_id = %s AND u.is_active = true
            ORDER BY u.email
            """,
            (oid,),
        ).fetchall()
    return [
        {
            "user_id": str(row[0]),
            "email": str(row[1]),
            "display_name": row[2],
            "role": normalize_user_org_role(str(row[3])),
        }
        for row in rows
    ]


def upsert_user_org_grant(user_id: str, org_id: str, role: str) -> None:
    _require_postgres()
    grant = OrgGrant(org_id=org_id.strip(), role=normalize_user_org_role(role))
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        from local_rag.db.organization_store import ensure_organization

        ensure_organization(grant.org_id)
        conn.execute(
            """
            INSERT INTO user_org_grants (user_id, org_id, role)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id, org_id) DO UPDATE SET role = EXCLUDED.role
            """,
            (user_id, grant.org_id, grant.role),
        )
        conn.commit()
    log.info(
        "[auth] org grant change user=%s org=%s action=upsert role=%s",
        user_id,
        grant.org_id,
        grant.role,
    )
    invalidate_user_scope_cache(user_id)


def remove_user_org_grant(user_id: str, org_id: str) -> bool:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            "DELETE FROM user_org_grants WHERE user_id = %s AND org_id = %s",
            (user_id, org_id.strip()),
        )
        conn.commit()
        removed = cur.rowcount > 0
    if removed:
        log.info(
            "[auth] org grant change user=%s org=%s action=remove",
            user_id,
            org_id.strip(),
        )
        invalidate_user_scope_cache(user_id)
    return removed


def set_user_org_grants(
    user_id: str,
    grants: list[OrgGrant] | list[str],
    *,
    conn: object | None = None,
) -> None:
    _require_postgres()
    cleaned = _normalize_org_grants(grants)

    removed_orgs: list[str] = []

    def _apply(connection: object) -> None:
        ensure_schema(connection)
        from local_rag.db.organization_store import ensure_organization

        existing_rows = connection.execute(
            "SELECT org_id FROM user_org_grants WHERE user_id = %s",
            (user_id,),
        ).fetchall()
        existing_orgs = {str(r[0]).strip() for r in existing_rows if r and r[0]}
        new_orgs = {grant.org_id for grant in cleaned}
        removed = sorted(existing_orgs - new_orgs)
        removed_orgs.extend(removed)

        for grant in cleaned:
            ensure_organization(grant.org_id)
        connection.execute("DELETE FROM user_org_grants WHERE user_id = %s", (user_id,))
        for grant in cleaned:
            connection.execute(
                "INSERT INTO user_org_grants (user_id, org_id, role) VALUES (%s, %s, %s)",
                (user_id, grant.org_id, grant.role),
            )
        if removed:
            connection.execute(
                """
                UPDATE api_keys
                SET revoked_at = now()
                WHERE user_id = %s::uuid
                  AND revoked_at IS NULL
                  AND id IN (
                      SELECT key_id FROM api_key_orgs WHERE org_id = ANY(%s)
                  )
                """,
                (user_id, removed),
            )

    from local_rag.security.api_key_cache import invalidate_api_key_cache

    if conn is not None:
        _apply(conn)
        invalidate_user_scope_cache(user_id)
        if removed_orgs:
            invalidate_api_key_cache()
        return
    with get_postgres_connection(bypass_rls=True) as connection:
        _apply(connection)
        connection.commit()
    invalidate_user_scope_cache(user_id)
    if removed_orgs:
        invalidate_api_key_cache()


def change_user_password(
    user_id: str,
    new_plain_password: str,
    *,
    enable_password_login: bool = False,
) -> User:
    """Set a new password, clear ``must_change_password``, and optionally re-enable password login."""
    _require_postgres()
    from local_rag.security.org_security_policy import validate_password_for_org_ids

    grants = get_user_org_grants(user_id)
    validate_password_for_org_ids(new_plain_password, [grant.org_id for grant in grants])
    password_hashed = hash_password(new_plain_password)
    enable_clause = ", password_login_enabled = true" if enable_password_login else ""
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            UPDATE users
            SET password_hash = %s,
                must_change_password = false,
                password_changed_at = now(),
                token_version = token_version + 1{enable_clause}
            WHERE id = %s
            RETURNING {_USER_COLUMNS}
            """,
            (password_hashed, user_id),
        ).fetchone()
        if row is not None:
            conn.execute(
                """
                UPDATE refresh_tokens
                SET revoked_at = now()
                WHERE user_id = %s AND revoked_at IS NULL
                """,
                (user_id,),
            )
        conn.commit()
    if row is None:
        raise RuntimeError(f"User not found: {user_id}")
    invalidate_user_scope_cache(user_id)
    log.info("[auth] Password changed user_id=%s", user_id)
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
    log.info("[auth] Token version bumped user_id=%s version=%d", user_id, int(row[0]))
    return int(row[0])


def revoke_all_refresh_tokens_for_user(user_id: str) -> int:
    """Revoke every active refresh token belonging to ``user_id``."""
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            UPDATE refresh_tokens
            SET revoked_at = now()
            WHERE user_id = %s AND revoked_at IS NULL
            RETURNING id
            """,
            (user_id,),
        ).fetchall()
        conn.commit()
    count = len(rows)
    if count:
        log.info("[auth] Revoked all refresh tokens user_id=%s count=%d", user_id, count)
    return count


def deactivate_user(user_id: str) -> None:
    _require_postgres()
    from local_rag.security.api_key_cache import invalidate_api_key_cache

    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute("UPDATE users SET is_active = false WHERE id = %s", (user_id,))
        conn.execute(
            """
            UPDATE refresh_tokens
            SET revoked_at = now()
            WHERE user_id = %s AND revoked_at IS NULL
            """,
            (user_id,),
        )
        conn.execute(
            """
            UPDATE api_keys
            SET revoked_at = now()
            WHERE user_id = %s::uuid AND revoked_at IS NULL
            """,
            (user_id,),
        )
        conn.commit()
    invalidate_api_key_cache()
    log.info("[auth] User deactivated user_id=%s", user_id)
    bump_token_version(user_id)


def issue_refresh_token(
    user_id: str,
    *,
    expire_minutes: int | None = None,
    expires_at: datetime | None = None,
) -> tuple[str, RefreshTokenRecord]:
    """Persist hashed refresh token; return ``(plaintext, record)`` once.

    ``expires_at`` keeps an existing deadline. Trial refresh uses it so a
    renewed token cannot outlive the original trial session.
    """
    _require_postgres()
    plaintext = secrets.token_urlsafe(48)
    token_hash = hash_api_key_secret(plaintext)
    if expires_at is None:
        expires_at = datetime.now(UTC) + timedelta(minutes=refresh_expire_minutes(expire_minutes))
    elif expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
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
    log.info("[auth] Refresh token issued user_id=%s token_id=%s", user_id, record.id)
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
        revoked = cur.rowcount > 0
    if revoked:
        log.info("[auth] Refresh token revoked")
    return revoked

def record_terms_acceptance(user_id: str, terms_version: str) -> None:
    """Persist the user's Terms of Service & Privacy Policy acceptance timestamp and version."""
    _require_postgres()
    version = (terms_version or "").strip()[:32]
    if not version:
        return
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE users
            SET terms_accepted_at = now(),
                terms_version = %s
            WHERE id = %s
            """,
            (version, user_id),
        )
        conn.commit()
