"""Progressive password login and MFA attempt lockout store."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from local_rag.db import postgres as pg_db
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.logger import log

MFA_MAX_ATTEMPTS = 5
MFA_LOCKOUT_SECONDS = 300

_PASSWORD_TIERS: tuple[tuple[int, int], ...] = (
    (11, 900),
    (8, 300),
    (5, 60),
)

_mem_lock = threading.Lock()
_mem_buckets: dict[str, tuple[int, datetime | None]] = {}


@dataclass(frozen=True)
class LockoutState:
    locked: bool
    retry_after_seconds: int = 0
    failed_attempts: int = 0
    remaining_attempts: int | None = None


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _password_bucket(email: str) -> str:
    return f"pw:{(email or '').strip().lower()}"


def _mfa_bucket(user_id: str) -> str:
    return f"mfa:{(user_id or '').strip()}"


def _password_lockout_seconds(attempts: int) -> int:
    for threshold, duration in _PASSWORD_TIERS:
        if attempts >= threshold:
            return duration
    return 0


def _password_remaining(attempts: int) -> int:
    for threshold, _ in reversed(_PASSWORD_TIERS):
        if attempts < threshold:
            return threshold - attempts
    return 0


def _read_bucket(bucket_key: str) -> tuple[int, datetime | None]:
    if is_postgres_store_enabled() and pg_db._pool is not None:
        try:
            with get_postgres_connection(bypass_rls=True) as conn:
                ensure_schema(conn)
                row = conn.execute(
                    "SELECT failed_attempts, locked_until FROM auth_lockouts WHERE bucket_key = %s",
                    (bucket_key,),
                ).fetchone()
            if row is None:
                return 0, None
            return int(row[0]), _as_utc(row[1])
        except Exception as exc:
            log.debug("[auth_lockout] DB read fallback bucket=%s err=%s", bucket_key[:16], exc)
    with _mem_lock:
        return _mem_buckets.get(bucket_key, (0, None))


def _atomic_increment_password_bucket(bucket_key: str) -> tuple[int, int]:
    """Atomically increment failed_attempts and compute lockout duration."""
    if is_postgres_store_enabled() and pg_db._pool is not None:
        try:
            with get_postgres_connection(bypass_rls=True) as conn:
                ensure_schema(conn)
                row = conn.execute(
                    """
                    INSERT INTO auth_lockouts (bucket_key, failed_attempts, locked_until, updated_at)
                    VALUES (%s, 1, NULL, now())
                    ON CONFLICT (bucket_key) DO UPDATE
                    SET failed_attempts = auth_lockouts.failed_attempts + 1,
                        locked_until = CASE
                            WHEN auth_lockouts.failed_attempts + 1 >= 11 THEN now() + interval '900 seconds'
                            WHEN auth_lockouts.failed_attempts + 1 >= 8 THEN now() + interval '300 seconds'
                            WHEN auth_lockouts.failed_attempts + 1 >= 5 THEN now() + interval '60 seconds'
                            ELSE NULL
                        END,
                        updated_at = now()
                    RETURNING failed_attempts
                    """,
                    (bucket_key,),
                ).fetchone()
                conn.commit()
            if row is not None:
                attempts = int(row[0])
                return attempts, _password_lockout_seconds(attempts)
        except Exception as exc:
            log.debug("[auth_lockout] DB atomic password increment fallback bucket=%s err=%s", bucket_key[:16], exc)
    with _mem_lock:
        attempts, _ = _mem_buckets.get(bucket_key, (0, None))
        next_attempts = attempts + 1
        duration = _password_lockout_seconds(next_attempts)
        locked_until = datetime.now(UTC) + timedelta(seconds=duration) if duration > 0 else None
        _mem_buckets[bucket_key] = (next_attempts, locked_until)
        return next_attempts, duration


def _atomic_increment_mfa_bucket(bucket_key: str) -> tuple[int, bool]:
    """Atomically increment MFA failed_attempts, resetting if prior lockout expired."""
    if is_postgres_store_enabled() and pg_db._pool is not None:
        try:
            with get_postgres_connection(bypass_rls=True) as conn:
                ensure_schema(conn)
                row = conn.execute(
                    """
                    INSERT INTO auth_lockouts (bucket_key, failed_attempts, locked_until, updated_at)
                    VALUES (%s, 1, NULL, now())
                    ON CONFLICT (bucket_key) DO UPDATE
                    SET failed_attempts = CASE
                            WHEN auth_lockouts.locked_until IS NOT NULL AND auth_lockouts.locked_until <= now() THEN 1
                            ELSE auth_lockouts.failed_attempts + 1
                        END,
                        locked_until = CASE
                            WHEN auth_lockouts.locked_until IS NOT NULL AND auth_lockouts.locked_until <= now() THEN NULL
                            WHEN auth_lockouts.failed_attempts + 1 >= %s THEN now() + (%s * interval '1 second')
                            ELSE NULL
                        END,
                        updated_at = now()
                    RETURNING failed_attempts, locked_until
                    """,
                    (bucket_key, MFA_MAX_ATTEMPTS, MFA_LOCKOUT_SECONDS),
                ).fetchone()
                conn.commit()
            if row is not None:
                attempts = int(row[0])
                locked = row[1] is not None and _as_utc(row[1]) > datetime.now(UTC)
                return attempts, locked
        except Exception as exc:
            log.debug("[auth_lockout] DB atomic MFA increment fallback bucket=%s err=%s", bucket_key[:16], exc)
    now = datetime.now(UTC)
    with _mem_lock:
        attempts, locked_until = _mem_buckets.get(bucket_key, (0, None))
        if locked_until is not None and locked_until <= now:
            attempts = 0
        next_attempts = attempts + 1
        if next_attempts >= MFA_MAX_ATTEMPTS:
            _mem_buckets[bucket_key] = (next_attempts, now + timedelta(seconds=MFA_LOCKOUT_SECONDS))
            return next_attempts, True
        _mem_buckets[bucket_key] = (next_attempts, None)
        return next_attempts, False


def _delete_bucket(bucket_key: str) -> None:
    if is_postgres_store_enabled() and pg_db._pool is not None:
        try:
            with get_postgres_connection(bypass_rls=True) as conn:
                ensure_schema(conn)
                conn.execute("DELETE FROM auth_lockouts WHERE bucket_key = %s", (bucket_key,))
                conn.commit()
        except Exception as exc:
            log.debug("[auth_lockout] DB delete fallback bucket=%s err=%s", bucket_key[:16], exc)
    with _mem_lock:
        _mem_buckets.pop(bucket_key, None)


def reset_in_memory_lockouts() -> None:
    """Test helper: clear in-memory lockout state."""
    with _mem_lock:
        _mem_buckets.clear()


def check_password_lockout(email: str) -> LockoutState:
    attempts, locked_until = _read_bucket(_password_bucket(email))
    now = datetime.now(UTC)
    if locked_until is not None and locked_until > now:
        retry = max(1, int((locked_until - now).total_seconds()))
        return LockoutState(locked=True, retry_after_seconds=retry, failed_attempts=attempts, remaining_attempts=0)
    return LockoutState(
        locked=False,
        failed_attempts=attempts,
        remaining_attempts=_password_remaining(attempts),
    )


def record_password_failure(email: str) -> LockoutState:
    next_attempts, duration = _atomic_increment_password_bucket(_password_bucket(email))
    if duration > 0:
        return LockoutState(locked=True, retry_after_seconds=duration, failed_attempts=next_attempts, remaining_attempts=0)
    return LockoutState(
        locked=False,
        failed_attempts=next_attempts,
        remaining_attempts=_password_remaining(next_attempts),
    )


def clear_password_lockout(email: str) -> None:
    _delete_bucket(_password_bucket(email))


def check_mfa_lockout(user_id: str) -> LockoutState:
    attempts, locked_until = _read_bucket(_mfa_bucket(user_id))
    now = datetime.now(UTC)
    if locked_until is not None and locked_until > now:
        retry = max(1, int((locked_until - now).total_seconds()))
        return LockoutState(locked=True, retry_after_seconds=retry, failed_attempts=attempts, remaining_attempts=0)
    if locked_until is not None and locked_until <= now:
        _delete_bucket(_mfa_bucket(user_id))
        attempts = 0
    return LockoutState(
        locked=False,
        failed_attempts=attempts,
        remaining_attempts=max(0, MFA_MAX_ATTEMPTS - attempts),
    )


def record_mfa_failure(user_id: str) -> LockoutState:
    next_attempts, locked = _atomic_increment_mfa_bucket(_mfa_bucket(user_id))
    if locked:
        return LockoutState(
            locked=True,
            retry_after_seconds=MFA_LOCKOUT_SECONDS,
            failed_attempts=next_attempts,
            remaining_attempts=0,
        )
    return LockoutState(
        locked=False,
        failed_attempts=next_attempts,
        remaining_attempts=max(0, MFA_MAX_ATTEMPTS - next_attempts),
    )


def clear_mfa_lockout(user_id: str) -> None:
    _delete_bucket(_mfa_bucket(user_id))
