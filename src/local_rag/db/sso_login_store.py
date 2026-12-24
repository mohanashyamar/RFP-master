"""Server-side SSO login attempts and SAML assertion replay tracking."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text

_ATTEMPT_TTL = timedelta(minutes=10)


@dataclass(frozen=True)
class SsoLoginAttempt:
    org_id: str
    provider: str
    nonce: str
    code_verifier: str | None
    saml_request_id: str | None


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
                saml_request_id, expires_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                hash_sso_state(state_value),
                oid,
                provider_value,
                nonce_value,
                verifier_enc,
                (saml_request_id or "").strip() or None,
                expires_at,
            ),
        )
        conn.commit()


def consume_sso_login_attempt(state: str) -> SsoLoginAttempt:
    """Mark a login attempt used. A missing, expired, or reused state fails."""
    _require_postgres()
    state_value = (state or "").strip()
    if not state_value:
        raise ValueError("Invalid SSO state.")
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE sso_login_attempts
            SET consumed_at = now()
            WHERE state_hash = %s
              AND consumed_at IS NULL
              AND expires_at > now()
            RETURNING org_id, provider, nonce, code_verifier_enc, saml_request_id
            """,
            (hash_sso_state(state_value),),
        ).fetchone()
        conn.commit()
    if row is None:
        raise ValueError("Invalid SSO state.")
    verifier_enc = str(row[3]) if row[3] else ""
    verifier = decrypt_text(verifier_enc) if verifier_enc else None
    return SsoLoginAttempt(
        org_id=str(row[0]),
        provider=str(row[1]),
        nonce=str(row[2]),
        code_verifier=verifier,
        saml_request_id=str(row[4]) if row[4] else None,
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
