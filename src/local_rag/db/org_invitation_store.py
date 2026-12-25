"""Organization invitation persistence. Tokens are stored only as hashes."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.security.api_key_hash import hash_api_key_secret

INVITATION_TTL = timedelta(days=7)


@dataclass(frozen=True)
class OrgInvitation:
    id: str
    org_id: str
    email: str
    role: str
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    invited_by: str | None


def hash_invitation_token(token: str) -> str:
    return hash_api_key_secret(token)


def new_invitation_token() -> str:
    return secrets.token_urlsafe(32)


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres and DATABASE_URL are required for invitations.")


def _row_to_invitation(row: tuple[object, ...]) -> OrgInvitation:
    return OrgInvitation(
        id=str(row[0]),
        org_id=str(row[1]),
        email=str(row[2]),
        role=str(row[3]),
        expires_at=row[4],  # type: ignore[arg-type]
        accepted_at=row[5],  # type: ignore[arg-type]
        revoked_at=row[6],  # type: ignore[arg-type]
        invited_by=str(row[7]) if row[7] else None,
    )


_COLUMNS = "id, org_id, email, role, expires_at, accepted_at, revoked_at, invited_by"


def create_invitation(
    *,
    org_id: str,
    email: str,
    role: str,
    invited_by: str | None,
) -> tuple[OrgInvitation, str]:
    _require_postgres()
    oid = (org_id or "").strip().lower()
    normalized_email = (email or "").strip().lower()
    role_value = (role or "").strip()
    if not oid or not normalized_email or not role_value:
        raise ValueError("Invitation is incomplete.")
    token = new_invitation_token()
    expires_at = datetime.now(UTC) + INVITATION_TTL
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        pending = conn.execute(
            """
            SELECT id FROM org_invitations
            WHERE org_id = %s AND email = %s
              AND accepted_at IS NULL AND revoked_at IS NULL
              AND expires_at > now()
            """,
            (oid, normalized_email),
        ).fetchone()
        if pending is not None:
            raise ValueError("An invitation is already pending for this email.")
        row = conn.execute(
            f"""
            INSERT INTO org_invitations (org_id, email, role, token_hash, expires_at, invited_by)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNS}
            """,
            (oid, normalized_email, role_value, hash_invitation_token(token), expires_at, invited_by),
        ).fetchone()
        conn.commit()
    if row is None:
        raise RuntimeError("Failed to create invitation.")
    return _row_to_invitation(row), token


def list_pending_invitations(org_id: str) -> list[OrgInvitation]:
    _require_postgres()
    oid = (org_id or "").strip().lower()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            f"""
            SELECT {_COLUMNS}
            FROM org_invitations
            WHERE org_id = %s
              AND accepted_at IS NULL
              AND revoked_at IS NULL
              AND expires_at > now()
            ORDER BY created_at DESC
            """,
            (oid,),
        ).fetchall()
    return [_row_to_invitation(row) for row in rows]


def get_invitation_for_org(org_id: str, invitation_id: str) -> OrgInvitation | None:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            SELECT {_COLUMNS}
            FROM org_invitations
            WHERE org_id = %s AND id = %s
            """,
            ((org_id or "").strip().lower(), (invitation_id or "").strip()),
        ).fetchone()
    return _row_to_invitation(row) if row is not None else None


def get_invitation_by_id(invitation_id: str) -> OrgInvitation | None:
    _require_postgres()
    inv_id = (invitation_id or "").strip()
    if not inv_id:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            SELECT {_COLUMNS}
            FROM org_invitations
            WHERE id = %s
            """,
            (inv_id,),
        ).fetchone()
    return _row_to_invitation(row) if row is not None else None


def get_invitation_by_token(token: str) -> OrgInvitation | None:
    _require_postgres()
    token_value = (token or "").strip()
    if not token_value:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            SELECT {_COLUMNS}
            FROM org_invitations
            WHERE token_hash = %s
            """,
            (hash_invitation_token(token_value),),
        ).fetchone()
    return _row_to_invitation(row) if row is not None else None


def invitation_is_open(invitation: OrgInvitation, *, now: datetime | None = None) -> bool:
    current = now or datetime.now(UTC)
    expires = invitation.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    return invitation.accepted_at is None and invitation.revoked_at is None and expires > current


def revoke_invitation(org_id: str, invitation_id: str) -> bool:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE org_invitations
            SET revoked_at = now()
            WHERE org_id = %s AND id = %s
              AND accepted_at IS NULL AND revoked_at IS NULL
            RETURNING id
            """,
            ((org_id or "").strip().lower(), (invitation_id or "").strip()),
        ).fetchone()
        conn.commit()
    return row is not None


def rotate_invitation_token(org_id: str, invitation_id: str) -> tuple[OrgInvitation, str] | None:
    _require_postgres()
    token = new_invitation_token()
    expires_at = datetime.now(UTC) + INVITATION_TTL
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            UPDATE org_invitations
            SET token_hash = %s, expires_at = %s
            WHERE org_id = %s AND id = %s
              AND accepted_at IS NULL AND revoked_at IS NULL
            RETURNING {_COLUMNS}
            """,
            (
                hash_invitation_token(token),
                expires_at,
                (org_id or "").strip().lower(),
                (invitation_id or "").strip(),
            ),
        ).fetchone()
        conn.commit()
    if row is None:
        return None
    return _row_to_invitation(row), token


def mark_invitation_accepted(invitation_id: str) -> bool:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE org_invitations
            SET accepted_at = now()
            WHERE id = %s
              AND accepted_at IS NULL
              AND revoked_at IS NULL
              AND expires_at > now()
            RETURNING id
            """,
            ((invitation_id or "").strip(),),
        ).fetchone()
        conn.commit()
    return row is not None


def has_accepted_invitation(org_id: str, email: str) -> bool:
    """Return True if email has an accepted invitation for org_id."""
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip().lower()
    normalized = (email or "").strip().lower()
    if not oid or not normalized:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT 1 FROM org_invitations
            WHERE org_id = %s AND email = %s AND accepted_at IS NOT NULL
            LIMIT 1
            """,
            (oid, normalized),
        ).fetchone()
    return row is not None


def purge_expired_invitations(*, older_than_days: int = 30) -> int:
    """Delete expired, revoked, or accepted invitation rows older than retention."""
    if not is_postgres_store_enabled():
        return 0
    cutoff = datetime.now(UTC) - timedelta(days=max(1, int(older_than_days)))
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            DELETE FROM org_invitations
            WHERE (accepted_at IS NOT NULL AND accepted_at < %s)
               OR (revoked_at IS NOT NULL AND revoked_at < %s)
               OR (expires_at < %s)
            RETURNING id
            """,
            (cutoff, cutoff, cutoff),
        ).fetchall()
        conn.commit()
    return len(rows)
