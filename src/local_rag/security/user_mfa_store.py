"""Persist per-user TOTP MFA configuration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text
from local_rag.security.mfa_totp import generate_totp_secret, verify_totp_code


@dataclass(frozen=True)
class UserMfaRecord:
    user_id: str
    secret_plain: str
    verified: bool
    verified_at: datetime | None = None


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
            SELECT secret_enc, verified, verified_at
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
            INSERT INTO user_mfa_totp (user_id, secret_enc, verified, created_at, verified_at)
            VALUES (%s, %s, false, %s, NULL)
            ON CONFLICT (user_id) DO UPDATE SET
                secret_enc = EXCLUDED.secret_enc,
                verified = false,
                created_at = EXCLUDED.created_at,
                verified_at = NULL
            """,
            (uid, secret_enc, now),
        )
        conn.commit()
    return secret


def confirm_user_mfa_setup(user_id: str, code: str) -> bool:
    record = get_user_mfa_record(user_id)
    if record is None or not verify_totp_code(record.secret_plain, code):
        return False
    uid = (user_id or "").strip()
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE user_mfa_totp
            SET verified = true, verified_at = %s
            WHERE user_id = %s
            """,
            (now, uid),
        )
        conn.commit()
    return True


def verify_user_mfa_code(user_id: str, code: str) -> bool:
    record = get_user_mfa_record(user_id)
    if record is None or not record.verified:
        return False
    return verify_totp_code(record.secret_plain, code)
