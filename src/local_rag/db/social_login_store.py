"""Social login attempts and linked provider identities."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text
from local_rag.security.social_providers import SOCIAL_PROVIDERS

_ATTEMPT_TTL = timedelta(minutes=10)


@dataclass(frozen=True)
class SocialLoginAttempt:
    provider: str
    nonce: str
    code_verifier: str


@dataclass(frozen=True)
class SocialIdentity:
    provider: str
    subject: str
    user_id: str
    email: str


def hash_social_state(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("Social login requires PROJECT_STORE=postgres.")


def create_social_login_attempt(
    *,
    state: str,
    provider: str,
    nonce: str,
    code_verifier: str,
) -> None:
    _require_postgres()
    state_value = (state or "").strip()
    provider_value = (provider or "").strip().lower()
    nonce_value = (nonce or "").strip()
    verifier = (code_verifier or "").strip()
    if not state_value or provider_value not in SOCIAL_PROVIDERS or not nonce_value or not verifier:
        raise ValueError("Social login attempt is incomplete.")
    expires_at = datetime.now(UTC) + _ATTEMPT_TTL
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO social_login_attempts (
                state_hash, provider, nonce, code_verifier_enc, expires_at
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                hash_social_state(state_value),
                provider_value,
                nonce_value,
                encrypt_text(verifier),
                expires_at,
            ),
        )
        conn.commit()


def consume_social_login_attempt(state: str) -> SocialLoginAttempt:
    """Mark a social login attempt used. Missing, expired, or reused state fails."""
    _require_postgres()
    state_value = (state or "").strip()
    if not state_value:
        raise ValueError("Invalid social login state.")
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE social_login_attempts
            SET consumed_at = NOW()
            WHERE state_hash = %s
              AND consumed_at IS NULL
              AND expires_at > NOW()
            RETURNING provider, nonce, code_verifier_enc
            """,
            (hash_social_state(state_value),),
        ).fetchone()
        conn.commit()
    if row is None:
        raise ValueError("Invalid social login state.")
    verifier = decrypt_text(str(row[2] or ""))
    if not verifier:
        raise ValueError("Social login verifier is missing.")
    return SocialLoginAttempt(provider=str(row[0]), nonce=str(row[1]), code_verifier=verifier)


def get_social_identity(provider: str, subject: str) -> SocialIdentity | None:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT provider, subject, user_id, email
            FROM user_social_identities
            WHERE provider = %s AND subject = %s
            """,
            ((provider or "").strip().lower(), (subject or "").strip()),
        ).fetchone()
    if row is None:
        return None
    return SocialIdentity(
        provider=str(row[0]),
        subject=str(row[1]),
        user_id=str(row[2]),
        email=str(row[3]),
    )


def user_has_social_provider(user_id: str, provider: str) -> bool:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT 1
            FROM user_social_identities
            WHERE user_id = %s AND provider = %s
            """,
            (user_id, (provider or "").strip().lower()),
        ).fetchone()
    return row is not None


def link_social_identity(*, provider: str, subject: str, user_id: str, email: str) -> None:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO user_social_identities (provider, subject, user_id, email)
            VALUES (%s, %s, %s, %s)
            """,
            (
                (provider or "").strip().lower(),
                (subject or "").strip(),
                user_id,
                (email or "").strip().lower(),
            ),
        )
        conn.commit()
