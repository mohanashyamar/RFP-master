"""CRUD for org_security_config."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_config_patch import patch_field, patch_optional
from local_rag.db.org_security_config_types import (
    DEFAULT_PASSWORD_MIN_LENGTH,
    DEFAULT_SESSION_TIMEOUT_MINUTES,
    OrgSecurityConfigRow,
)
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled


def _row_from_db(org_id: str, row: tuple[Any, ...]) -> OrgSecurityConfigRow:
    return OrgSecurityConfigRow(
        org_id=org_id,
        password_min_length=int(row[0]),
        password_require_numbers=bool(row[1]),
        password_require_uppercase=bool(row[2]),
        password_require_special=bool(row[3]),
        password_max_age_days=int(row[4]) if row[4] is not None else None,
        mfa_required=bool(row[5]),
        session_timeout_minutes=int(row[6]),
        updated_at=row[7],
    )


def get_org_security_config(org_id: str) -> OrgSecurityConfigRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT password_min_length, password_require_numbers, password_require_uppercase,
                   password_require_special, password_max_age_days, mfa_required,
                   session_timeout_minutes, updated_at
            FROM org_security_config
            WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(oid, row)


def default_org_security_config(org_id: str) -> OrgSecurityConfigRow:
    return OrgSecurityConfigRow(org_id=(org_id or "").strip())


def upsert_org_security_config(
    org_id: str,
    *,
    password_min_length: int | None = None,
    password_require_numbers: bool | None = None,
    password_require_uppercase: bool | None = None,
    password_require_special: bool | None = None,
    password_max_age_days: int | None = None,
    clear_password_max_age_days: bool = False,
    mfa_required: bool | None = None,
    session_timeout_minutes: int | None = None,
) -> OrgSecurityConfigRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org security config.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    existing = get_org_security_config(oid)
    now = datetime.now(UTC)
    max_age = None if clear_password_max_age_days else patch_optional(
        password_max_age_days, existing, "password_max_age_days",
    )
    values = {
        "password_min_length": patch_field(
            password_min_length, existing, "password_min_length", default=DEFAULT_PASSWORD_MIN_LENGTH,
        ),
        "password_require_numbers": patch_field(
            password_require_numbers, existing, "password_require_numbers", default=False,
        ),
        "password_require_uppercase": patch_field(
            password_require_uppercase, existing, "password_require_uppercase", default=False,
        ),
        "password_require_special": patch_field(
            password_require_special, existing, "password_require_special", default=False,
        ),
        "password_max_age_days": max_age,
        "mfa_required": patch_field(mfa_required, existing, "mfa_required", default=False),
        "session_timeout_minutes": patch_field(
            session_timeout_minutes, existing, "session_timeout_minutes", default=DEFAULT_SESSION_TIMEOUT_MINUTES,
        ),
    }
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_security_config (
                org_id, password_min_length, password_require_numbers, password_require_uppercase,
                password_require_special, password_max_age_days, mfa_required,
                session_timeout_minutes, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                password_min_length = EXCLUDED.password_min_length,
                password_require_numbers = EXCLUDED.password_require_numbers,
                password_require_uppercase = EXCLUDED.password_require_uppercase,
                password_require_special = EXCLUDED.password_require_special,
                password_max_age_days = EXCLUDED.password_max_age_days,
                mfa_required = EXCLUDED.mfa_required,
                session_timeout_minutes = EXCLUDED.session_timeout_minutes,
                updated_at = EXCLUDED.updated_at
            """,
            (
                oid,
                values["password_min_length"],
                values["password_require_numbers"],
                values["password_require_uppercase"],
                values["password_require_special"],
                values["password_max_age_days"],
                values["mfa_required"],
                values["session_timeout_minutes"],
                now,
            ),
        )
        conn.commit()
    return OrgSecurityConfigRow(org_id=oid, updated_at=now, **values)


def delete_org_security_config(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM org_security_config WHERE org_id = %s", (oid,))
        conn.commit()
        return bool(cur.rowcount)
