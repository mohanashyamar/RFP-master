"""Postgres-backed 6-digit email OTP verification & password reset store."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled

PURPOSE_SIGNUP_VERIFY = "signup_verify"
PURPOSE_PASSWORD_RESET = "password_reset"
PURPOSE_SOCIAL_EMAIL_VERIFY = "social_email_verify"
PURPOSE_EMAIL_CHANGE = "email_change"
PURPOSE_EMAIL_VERIFY = "email_verify"
PURPOSE_OTP_LOGIN = "otp_login"
PURPOSE_ACCOUNT_DELETE = "account_delete"
VALID_PURPOSES = frozenset({
    PURPOSE_SIGNUP_VERIFY,
    PURPOSE_PASSWORD_RESET,
    PURPOSE_SOCIAL_EMAIL_VERIFY,
    PURPOSE_EMAIL_CHANGE,
    PURPOSE_EMAIL_VERIFY,
    PURPOSE_OTP_LOGIN,
    PURPOSE_ACCOUNT_DELETE,
})

OTP_TTL_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60


@dataclass(frozen=True)
class AuthEmailCodeRecord:
    id: str
    email: str
    purpose: str
    user_id: str | None
    payload: dict[str, Any] | None
    attempts: int
    max_attempts: int
    expires_at: datetime
    consumed_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class VerifyCodeResult:
    ok: bool
    reason: str
    record: AuthEmailCodeRecord | None = None
    attempts_remaining: int = 0


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres and DATABASE_URL are required for email OTP codes.")


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _validate_purpose(purpose: str) -> str:
    cleaned = (purpose or "").strip()
    if cleaned not in VALID_PURPOSES:
        raise ValueError(f"Unsupported email code purpose: {purpose!r}")
    return cleaned


def _hmac_key() -> bytes:
    secret = (
        os.getenv("AUTH_OTP_SECRET", "").strip()
        or os.getenv("JWT_SECRET_KEY", "").strip()
        or os.getenv("DB_ENCRYPTION_KEY", "").strip()
    )
    if not secret:
        raise RuntimeError("JWT_SECRET_KEY or AUTH_OTP_SECRET must be configured for email OTP hashing.")
    return secret.encode("utf-8")


def generate_otp_code() -> str:
    """Return a cryptographically random 6-digit numeric OTP string."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp_code(*, email: str, purpose: str, salt: str, code: str) -> str:
    normalized = _normalize_email(email)
    msg = f"{purpose}:{normalized}:{salt}:{code.strip()}".encode("utf-8")
    return hmac.new(_hmac_key(), msg, hashlib.sha256).hexdigest()


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _parse_payload(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except (ValueError, TypeError):
        return None


def _row_to_record(row: tuple[Any, ...]) -> AuthEmailCodeRecord:
    return AuthEmailCodeRecord(
        id=str(row[0]),
        email=str(row[1]),
        purpose=str(row[2]),
        user_id=str(row[3]) if row[3] is not None else None,
        payload=_parse_payload(row[4]),
        attempts=int(row[5]),
        max_attempts=int(row[6]),
        expires_at=_as_utc(row[7]),
        consumed_at=_as_utc(row[8]) if row[8] is not None else None,
        created_at=_as_utc(row[9]),
    )


def invalidate_active_codes(email: str, purpose: str) -> int:
    """Invalidate all unconsumed codes for (email, purpose)."""
    _require_postgres()
    normalized = _normalize_email(email)
    valid_purpose = _validate_purpose(purpose)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            UPDATE auth_email_codes
            SET consumed_at = now()
            WHERE email = %s AND purpose = %s AND consumed_at IS NULL
            RETURNING id
            """,
            (normalized, valid_purpose),
        ).fetchall()
        conn.commit()
    return len(rows)


def create_email_code(
    *,
    email: str,
    purpose: str,
    user_id: str | None = None,
    payload: dict[str, Any] | None = None,
    ttl_minutes: int = OTP_TTL_MINUTES,
    max_attempts: int = OTP_MAX_ATTEMPTS,
) -> tuple[str, AuthEmailCodeRecord]:
    """Invalidate prior unconsumed codes and persist a fresh hashed 6-digit OTP."""
    _require_postgres()
    normalized = _normalize_email(email)
    valid_purpose = _validate_purpose(purpose)
    code = generate_otp_code()
    salt = secrets.token_hex(16)
    code_hash = hash_otp_code(email=normalized, purpose=valid_purpose, salt=salt, code=code)
    expires_at = datetime.now(UTC) + timedelta(minutes=max(1, int(ttl_minutes)))
    payload_json = json.dumps(payload) if payload is not None else None

    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE auth_email_codes
            SET consumed_at = now()
            WHERE email = %s AND purpose = %s AND consumed_at IS NULL
            """,
            (normalized, valid_purpose),
        )
        row = conn.execute(
            """
            INSERT INTO auth_email_codes (
                email, purpose, code_salt, code_hash, user_id, payload_json, max_attempts, expires_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, email, purpose, user_id, payload_json, attempts, max_attempts,
                      expires_at, consumed_at, created_at
            """,
            (normalized, valid_purpose, salt, code_hash, user_id, payload_json, max(1, int(max_attempts)), expires_at),
        ).fetchone()
        conn.commit()
    if row is None:
        raise RuntimeError("Failed to create email verification code.")
    return code, _row_to_record(row)


def get_latest_active_code(email: str, purpose: str) -> AuthEmailCodeRecord | None:
    """Return the latest unconsumed code record for (email, purpose), if any."""
    _require_postgres()
    normalized = _normalize_email(email)
    valid_purpose = _validate_purpose(purpose)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT id, email, purpose, user_id, payload_json, attempts, max_attempts,
                   expires_at, consumed_at, created_at
            FROM auth_email_codes
            WHERE email = %s AND purpose = %s AND consumed_at IS NULL
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (normalized, valid_purpose),
        ).fetchone()
    return _row_to_record(row) if row is not None else None


def seconds_until_resend_allowed(
    email: str,
    purpose: str,
    *,
    cooldown_seconds: int = OTP_RESEND_COOLDOWN_SECONDS,
) -> int:
    """Return remaining cooldown seconds before another code may be sent (0 if ready)."""
    _require_postgres()
    normalized = _normalize_email(email)
    valid_purpose = _validate_purpose(purpose)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT created_at
            FROM auth_email_codes
            WHERE email = %s AND purpose = %s
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (normalized, valid_purpose),
        ).fetchone()
    if row is None or row[0] is None:
        return 0
    elapsed = (datetime.now(UTC) - _as_utc(row[0])).total_seconds()
    remaining = int(cooldown_seconds - elapsed)
    return max(0, remaining)


def verify_and_consume_email_code(
    *,
    email: str,
    purpose: str,
    code: str,
) -> VerifyCodeResult:
    """Verify a 6-digit OTP in constant time; enforce expiry, attempt cap, and single use."""
    _require_postgres()
    normalized = _normalize_email(email)
    valid_purpose = _validate_purpose(purpose)
    cleaned_code = (code or "").strip()

    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT id, email, purpose, user_id, payload_json, attempts, max_attempts,
                   expires_at, consumed_at, created_at, code_salt, code_hash
            FROM auth_email_codes
            WHERE email = %s AND purpose = %s AND consumed_at IS NULL
            ORDER BY created_at DESC
            LIMIT 1
            FOR UPDATE
            """,
            (normalized, valid_purpose),
        ).fetchone()
        if row is None:
            conn.commit()
            return VerifyCodeResult(ok=False, reason="missing", attempts_remaining=0)

        code_id = str(row[0])
        attempts = int(row[5])
        max_attempts = int(row[6])
        expires_at = _as_utc(row[7])
        salt = str(row[10])
        stored_hash = str(row[11])

        now = datetime.now(UTC)
        if expires_at <= now:
            conn.execute(
                "UPDATE auth_email_codes SET consumed_at = now() WHERE id = %s",
                (code_id,),
            )
            conn.commit()
            return VerifyCodeResult(ok=False, reason="expired", attempts_remaining=0)

        if attempts >= max_attempts:
            conn.execute(
                "UPDATE auth_email_codes SET consumed_at = now() WHERE id = %s",
                (code_id,),
            )
            conn.commit()
            return VerifyCodeResult(ok=False, reason="locked", attempts_remaining=0)

        candidate_hash = hash_otp_code(
            email=normalized,
            purpose=valid_purpose,
            salt=salt,
            code=cleaned_code,
        )
        if not hmac.compare_digest(candidate_hash, stored_hash):
            new_attempts = attempts + 1
            remaining = max(0, max_attempts - new_attempts)
            if new_attempts >= max_attempts:
                conn.execute(
                    """
                    UPDATE auth_email_codes
                    SET attempts = %s, consumed_at = now()
                    WHERE id = %s
                    """,
                    (new_attempts, code_id),
                )
                conn.commit()
                return VerifyCodeResult(ok=False, reason="locked", attempts_remaining=0)
            conn.execute(
                "UPDATE auth_email_codes SET attempts = %s WHERE id = %s",
                (new_attempts, code_id),
            )
            conn.commit()
            return VerifyCodeResult(ok=False, reason="invalid", attempts_remaining=remaining)

        conn.execute(
            "UPDATE auth_email_codes SET consumed_at = now() WHERE id = %s",
            (code_id,),
        )
        conn.commit()
        record = _row_to_record(row[:10])
        return VerifyCodeResult(ok=True, reason="ok", record=record, attempts_remaining=max(0, max_attempts - attempts))
