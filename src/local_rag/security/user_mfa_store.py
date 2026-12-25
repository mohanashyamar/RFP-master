"""Persist per-user TOTP MFA configuration, replay state, and one-time recovery codes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from local_rag.db import postgres as pg_db
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text
from local_rag.security.api_key_hash import hash_api_key_secret
from local_rag.security.mfa_totp import (
    generate_recovery_codes,
    generate_totp_secret,
    normalize_recovery_code,
    verify_totp_code_with_step,
)


@dataclass(frozen=True)
class UserMfaRecord:
    user_id: str
    secret_plain: str
    verified: bool
    verified_at: datetime | None = None
    last_totp_step: int | None = None


def is_user_mfa_verified(user_id: str) -> bool:
    record = get_user_mfa_record(user_id)
    return record is not None and record.verified


def get_user_mfa_record(user_id: str) -> UserMfaRecord | None:
    if not is_postgres_store_enabled():
        return None
    uid = (user_id or "").strip()
    if not uid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT secret_enc, verified, verified_at, last_totp_step
            FROM user_mfa_totp
            WHERE user_id = %s
            """,
            (uid,),
        ).fetchone()
    if row is None:
        return None
    secret_plain = decrypt_text(str(row[0]))
    return UserMfaRecord(
        user_id=uid,
        secret_plain=secret_plain,
        verified=bool(row[1]),
        verified_at=row[2],
        last_totp_step=int(row[3]) if row[3] is not None else None,
    )


def begin_user_mfa_setup(user_id: str) -> str:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for MFA.")
    uid = (user_id or "").strip()
    if not uid:
        raise ValueError("user_id is required")
    secret = generate_totp_secret()
    secret_enc = encrypt_text(secret)
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO user_mfa_totp (user_id, secret_enc, verified, created_at, verified_at, last_totp_step)
            VALUES (%s, %s, false, %s, NULL, NULL)
            ON CONFLICT (user_id) DO UPDATE SET
                secret_enc = EXCLUDED.secret_enc,
                verified = false,
                created_at = EXCLUDED.created_at,
                verified_at = NULL,
                last_totp_step = NULL
            """,
            (uid, secret_enc, now),
        )
        conn.commit()
    return secret


def _replace_recovery_codes(conn, user_id: str, count: int = 8) -> list[str]:
    codes = generate_recovery_codes(count=count)
    conn.execute("DELETE FROM user_mfa_recovery_codes WHERE user_id = %s", (user_id,))
    for code in codes:
        code_hash = hash_api_key_secret(normalize_recovery_code(code))
        conn.execute(
            """
            INSERT INTO user_mfa_recovery_codes (user_id, code_hash)
            VALUES (%s, %s)
            """,
            (user_id, code_hash),
        )
    return codes


def confirm_user_mfa_setup_with_recovery_codes(user_id: str, code: str) -> list[str] | None:
    """Confirm TOTP enrollment, record step, and return one-time recovery codes (or None if invalid)."""
    record = get_user_mfa_record(user_id)
    if record is None:
        return None
    step = verify_totp_code_with_step(record.secret_plain, code, last_accepted_step=record.last_totp_step)
    if step is None:
        return None
    uid = (user_id or "").strip()
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE user_mfa_totp
            SET verified = true, verified_at = %s, last_totp_step = %s
            WHERE user_id = %s
            """,
            (now, step, uid),
        )
        recovery_codes = _replace_recovery_codes(conn, uid)
        conn.commit()
    return recovery_codes


def confirm_user_mfa_setup(user_id: str, code: str) -> bool:
    return confirm_user_mfa_setup_with_recovery_codes(user_id, code) is not None


def regenerate_user_recovery_codes(user_id: str) -> list[str]:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for MFA.")
    record = get_user_mfa_record(user_id)
    if record is None or not record.verified:
        raise ValueError("MFA must be enrolled before generating recovery codes.")
    uid = (user_id or "").strip()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        codes = _replace_recovery_codes(conn, uid)
        conn.commit()
    return codes


def consume_user_recovery_code(user_id: str, code: str) -> bool:
    """Consume a one-time hashed recovery code. Returns True only on first use."""
    if not is_postgres_store_enabled():
        return False
    normalized = normalize_recovery_code(code)
    if len(normalized) < 8:
        return False
    uid = (user_id or "").strip()
    code_hash = hash_api_key_secret(normalized)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            UPDATE user_mfa_recovery_codes
            SET used_at = now()
            WHERE user_id = %s AND code_hash = %s AND used_at IS NULL
            RETURNING id
            """,
            (uid, code_hash),
        ).fetchone()
        conn.commit()
    return row is not None


def verify_user_mfa_code(user_id: str, code: str) -> bool:
    """Verify a 6-digit TOTP code (rejecting replay) or a one-time recovery code."""
    record = get_user_mfa_record(user_id)
    if record is None or not record.verified:
        return False
    candidate = (code or "").strip()
    if candidate.isdigit() and len(candidate) == 6:
        step = verify_totp_code_with_step(
            record.secret_plain,
            candidate,
            last_accepted_step=record.last_totp_step,
        )
        if step is None:
            return False
        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            updated = conn.execute(
                """
                UPDATE user_mfa_totp
                SET last_totp_step = %s
                WHERE user_id = %s AND (last_totp_step IS NULL OR last_totp_step < %s)
                RETURNING user_id
                """,
                (step, record.user_id, step),
            ).fetchone()
            conn.commit()
        return updated is not None
    return consume_user_recovery_code(record.user_id, candidate)


def reset_user_mfa(user_id: str) -> bool:
    """Admin reset path for a lost authenticator: clears TOTP secret and recovery codes."""
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for MFA.")
    uid = (user_id or "").strip()
    if not uid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute("DELETE FROM user_mfa_recovery_codes WHERE user_id = %s", (uid,))
        cur = conn.execute("DELETE FROM user_mfa_totp WHERE user_id = %s", (uid,))
        conn.commit()
    return bool(cur.rowcount)
@dataclass(frozen=True)
class MfaVerifyResult:
    verified: bool
    used_recovery_code: bool = False
    recovery_codes_remaining: int | None = None


def count_remaining_recovery_codes(user_id: str) -> int:
    """Return the number of unused recovery codes for user_id."""
    if not is_postgres_store_enabled() or pg_db._pool is None:
        return 0
    uid = (user_id or "").strip()
    if not uid:
        return 0
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT COUNT(*)
            FROM user_mfa_recovery_codes
            WHERE user_id = %s AND used_at IS NULL
            """,
            (uid,),
        ).fetchone()
    return int(row[0]) if row is not None else 0


def verify_user_mfa_code_detailed(user_id: str, code: str) -> MfaVerifyResult:
    """Verify a 6-digit TOTP or recovery code and report whether a recovery code was consumed."""
    record = get_user_mfa_record(user_id)
    if record is None or not record.verified:
        return MfaVerifyResult(verified=False)
    candidate = (code or "").strip()
    if candidate.isdigit() and len(candidate) == 6:
        step = verify_totp_code_with_step(
            record.secret_plain,
            candidate,
            last_accepted_step=record.last_totp_step,
        )
        if step is None:
            return MfaVerifyResult(verified=False)
        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            updated = conn.execute(
                """
                UPDATE user_mfa_totp
                SET last_totp_step = %s
                WHERE user_id = %s AND (last_totp_step IS NULL OR last_totp_step < %s)
                RETURNING user_id
                """,
                (step, record.user_id, step),
            ).fetchone()
            conn.commit()
        return MfaVerifyResult(verified=updated is not None, used_recovery_code=False)
    if consume_user_recovery_code(record.user_id, candidate):
        return MfaVerifyResult(
            verified=True,
            used_recovery_code=True,
            recovery_codes_remaining=count_remaining_recovery_codes(record.user_id),
        )
    return MfaVerifyResult(verified=False)


def disable_user_mfa(user_id: str) -> bool:
    """Disable MFA for a user (caller must enforce org/admin policy first)."""
    return reset_user_mfa(user_id)
