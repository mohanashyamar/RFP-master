"""Server-side SSO login attempts and SAML assertion replay tracking."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text

_ATTEMPT_TTL = timedelta(minutes=10)


class SsoAttemptError(ValueError):
    """Raised when an SSO state cannot be consumed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class SsoLoginAttempt:
    org_id: str
    provider: str
    nonce: str
    code_verifier: str | None
    saml_request_id: str | None
    return_to: str | None = None


def hash_sso_state(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("SSO login attempts require PROJECT_STORE=postgres.")


def create_sso_login_attempt(
    *,
    state: str,
    org_id: str,
    provider: str,
    nonce: str,
    code_verifier: str | None = None,
    saml_request_id: str | None = None,
    return_to: str | None = None,
) -> None:
    _require_postgres()
    state_value = (state or "").strip()
    oid = (org_id or "").strip().lower()
    nonce_value = (nonce or "").strip()
    provider_value = (provider or "").strip().lower()
    if not state_value or not oid or not nonce_value or provider_value not in {"oidc", "saml"}:
        raise ValueError("SSO login attempt is incomplete.")
    verifier_enc = encrypt_text(code_verifier) if code_verifier else None
    expires_at = datetime.now(UTC) + _ATTEMPT_TTL
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO sso_login_attempts (
                state_hash, org_id, provider, nonce, code_verifier_enc,
                saml_request_id, expires_at, return_to
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                hash_sso_state(state_value),
                oid,
                provider_value,
                nonce_value,
                verifier_enc,
                (saml_request_id or "").strip() or None,
                expires_at,
                (return_to or "").strip() or None,
            ),
        )
        conn.commit()


def consume_sso_login_attempt(state: str) -> SsoLoginAttempt:
    """Mark a login attempt used. A missing, expired, or reused state fails."""
    _require_postgres()
    state_value = (state or "").strip()
    if not state_value:
        raise SsoAttemptError("state_invalid", "Invalid SSO state.")
    state_hash = hash_sso_state(state_value)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE sso_login_attempts
            SET consumed_at = now()
            WHERE state_hash = %s
              AND consumed_at IS NULL
              AND expires_at > now()
            RETURNING org_id, provider, nonce, code_verifier_enc, saml_request_id, return_to
            """,
            (state_hash,),
        ).fetchone()
        if row is None:
            existing = conn.execute(
                """
                SELECT consumed_at, expires_at <= now() AS is_expired
                FROM sso_login_attempts
                WHERE state_hash = %s
                """,
                (state_hash,),
            ).fetchone()
            conn.commit()
            if existing is not None and existing[0] is None and bool(existing[1]):
                raise SsoAttemptError("state_expired", "SSO login session expired.")
            raise SsoAttemptError("state_invalid", "Invalid SSO state.")
        conn.commit()
    verifier_enc = str(row[3]) if row[3] else ""
    verifier = decrypt_text(verifier_enc) if verifier_enc else None
    return SsoLoginAttempt(
        org_id=str(row[0]),
        provider=str(row[1]),
        nonce=str(row[2]),
        code_verifier=verifier,
        saml_request_id=str(row[4]) if row[4] else None,
        return_to=str(row[5]) if len(row) > 5 and row[5] else None,
    )


def remember_saml_assertion(*, assertion_id: str, org_id: str, expires_at: datetime) -> None:
    """Record an assertion id. A repeated id is a replay and fails."""
    _require_postgres()
    aid = (assertion_id or "").strip()
    oid = (org_id or "").strip().lower()
    if not aid or not oid:
        raise ValueError("SAML assertion id is required.")
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute("DELETE FROM saml_seen_assertions WHERE expires_at <= now()")
        inserted = conn.execute(
            """
            INSERT INTO saml_seen_assertions (assertion_id, org_id, expires_at)
            VALUES (%s, %s, %s)
            ON CONFLICT (assertion_id) DO NOTHING
            RETURNING assertion_id
            """,
            (aid, oid, expires_at),
        ).fetchone()
        conn.commit()
    if inserted is None:
        raise ValueError("SAML assertion was already used.")


def purge_stale_sso_attempts() -> dict[str, int]:
    """Delete expired or consumed SSO login attempts and expired SAML assertion records."""
    if not is_postgres_store_enabled():
        return {"sso_attempts": 0, "saml_assertions": 0}
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        attempts = conn.execute(
            """
            DELETE FROM sso_login_attempts
            WHERE expires_at <= now() OR consumed_at IS NOT NULL
            RETURNING state_hash
            """
        ).fetchall()
        assertions = conn.execute(
            "DELETE FROM saml_seen_assertions WHERE expires_at <= now() RETURNING assertion_id"
        ).fetchall()
        conn.commit()
    return {"sso_attempts": len(attempts), "saml_assertions": len(assertions)}
