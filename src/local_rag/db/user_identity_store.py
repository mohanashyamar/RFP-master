"""Stable SSO identity bindings (issuer + subject) and single-use exchange tokens."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled


@dataclass(frozen=True)
class UserIdentity:
    id: str
    user_id: str
    org_id: str
    issuer: str
    subject: str
    email_at_link: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for SSO identity bindings.")


def _row_to_identity(row: tuple[object, ...]) -> UserIdentity:
    return UserIdentity(
        id=str(row[0]),
        user_id=str(row[1]),
        org_id=str(row[2]),
        issuer=str(row[3]),
        subject=str(row[4]),
        email_at_link=str(row[5]),
        created_at=row[6],  # type: ignore[arg-type]
        updated_at=row[7],  # type: ignore[arg-type]
    )


def get_user_identity_by_issuer_subject(issuer: str, subject: str) -> UserIdentity | None:
    if not is_postgres_store_enabled():
        return None
    iss = (issuer or "").strip()
    sub = (subject or "").strip()
    if not iss or not sub:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT id, user_id, org_id, issuer, subject, email_at_link, created_at, updated_at
            FROM user_identities
            WHERE issuer = %s AND subject = %s
            """,
            (iss, sub),
        ).fetchone()
    return _row_to_identity(row) if row is not None else None


def link_user_identity(
    *,
    user_id: str,
    org_id: str,
    issuer: str,
    subject: str,
    email_at_link: str,
) -> UserIdentity:
    """Bind (issuer, subject) to user_id once. Fails if already bound to a different user."""
    _require_postgres()
    uid = (user_id or "").strip()
    oid = (org_id or "").strip().lower()
    iss = (issuer or "").strip()
    sub = (subject or "").strip()
    email = (email_at_link or "").strip().lower()
    if not uid or not oid or not iss or not sub:
        raise ValueError("SSO identity link requires user_id, org_id, issuer, and subject.")
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        existing = conn.execute(
            """
            SELECT id, user_id, org_id, issuer, subject, email_at_link, created_at, updated_at
            FROM user_identities
            WHERE issuer = %s AND subject = %s
            """,
            (iss, sub),
        ).fetchone()
        if existing is not None:
            if str(existing[1]) != uid:
                raise ValueError("This SSO identity is already linked to a different user.")
            return _row_to_identity(existing)
        row = conn.execute(
            """
            INSERT INTO user_identities (user_id, org_id, issuer, subject, email_at_link)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, user_id, org_id, issuer, subject, email_at_link, created_at, updated_at
            """,
            (uid, oid, iss, sub, email),
        ).fetchone()
        conn.commit()
    if row is None:
        raise RuntimeError("Failed to persist SSO user identity link.")
    return _row_to_identity(row)


def list_org_linked_user_ids(org_id: str) -> set[str]:
    if not is_postgres_store_enabled():
        return set()
    oid = (org_id or "").strip().lower()
    if not oid:
        return set()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            "SELECT DISTINCT user_id FROM user_identities WHERE org_id = %s",
            (oid,),
        ).fetchall()
    return {str(r[0]) for r in rows}


def consume_exchange_token_jti(
    *,
    jti: str,
    kind: str,
    expires_at: datetime,
) -> bool:
    """Record an exchange token jti once. Returns False if it was already consumed."""
    if not is_postgres_store_enabled():
        return True
    jti_val = (jti or "").strip()
    kind_val = (kind or "").strip().lower()
    if not jti_val or kind_val not in {"sso", "social"}:
        return False
    exp = expires_at if expires_at.tzinfo is not None else expires_at.replace(tzinfo=UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute("DELETE FROM consumed_exchange_tokens WHERE expires_at <= now()")
        inserted = conn.execute(
            """
            INSERT INTO consumed_exchange_tokens (jti, kind, expires_at)
            VALUES (%s, %s, %s)
            ON CONFLICT (jti) DO NOTHING
            RETURNING jti
            """,
            (jti_val, kind_val, exp),
        ).fetchone()
        conn.commit()
    return inserted is not None


def purge_consumed_exchange_tokens() -> int:
    if not is_postgres_store_enabled():
        return 0
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            "DELETE FROM consumed_exchange_tokens WHERE expires_at <= now() RETURNING jti"
        ).fetchall()
        conn.commit()
    return len(rows)
