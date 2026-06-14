"""CRUD for org_rate_limit_config."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_rate_limit_types import OrgRateLimitConfigRow
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.security.rate_limit.policy import policy_for_kind, RateLimitPolicyKind


def _defaults_from_env() -> OrgRateLimitConfigRow:
    return OrgRateLimitConfigRow(
        org_id="",
        general_per_minute=policy_for_kind(RateLimitPolicyKind.GENERAL).limit_per_minute,
        login_per_minute=policy_for_kind(RateLimitPolicyKind.AUTH_LOGIN).limit_per_minute,
        ingest_start_per_minute=policy_for_kind(RateLimitPolicyKind.INGEST_START).limit_per_minute,
        ingest_org_start_per_minute=policy_for_kind(RateLimitPolicyKind.INGEST_ORG_START).limit_per_minute,
    )


def _row_from_db(org_id: str, row: tuple[Any, ...]) -> OrgRateLimitConfigRow:
    return OrgRateLimitConfigRow(
        org_id=org_id,
        general_per_minute=int(row[0]),
        login_per_minute=int(row[1]),
        ingest_start_per_minute=int(row[2]),
        ingest_org_start_per_minute=int(row[3]),
        updated_at=row[4],
    )


def get_org_rate_limit_config(org_id: str) -> OrgRateLimitConfigRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT general_per_minute, login_per_minute, ingest_start_per_minute,
                   ingest_org_start_per_minute, updated_at
            FROM org_rate_limit_config
            WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(oid, row)


def upsert_org_rate_limit_config(
    org_id: str,
    *,
    general_per_minute: int,
    login_per_minute: int,
    ingest_start_per_minute: int,
    ingest_org_start_per_minute: int,
) -> OrgRateLimitConfigRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org rate limit config.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_rate_limit_config (
                org_id, general_per_minute, login_per_minute,
                ingest_start_per_minute, ingest_org_start_per_minute, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                general_per_minute = EXCLUDED.general_per_minute,
                login_per_minute = EXCLUDED.login_per_minute,
                ingest_start_per_minute = EXCLUDED.ingest_start_per_minute,
                ingest_org_start_per_minute = EXCLUDED.ingest_org_start_per_minute,
                updated_at = EXCLUDED.updated_at
            """,
            (
                oid,
                general_per_minute,
                login_per_minute,
                ingest_start_per_minute,
                ingest_org_start_per_minute,
                now,
            ),
        )
        conn.commit()
    return OrgRateLimitConfigRow(
        org_id=oid,
        general_per_minute=general_per_minute,
        login_per_minute=login_per_minute,
        ingest_start_per_minute=ingest_start_per_minute,
        ingest_org_start_per_minute=ingest_org_start_per_minute,
        updated_at=now,
    )


def effective_org_rate_limit_payload(org_id: str) -> dict[str, int | str]:
    """Return stored config merged with platform env defaults for API responses."""
    defaults = _defaults_from_env()
    row = get_org_rate_limit_config(org_id)
    source = row if row is not None else defaults
    return {
        "org_id": (org_id or "").strip(),
        "general_per_minute": source.general_per_minute,
        "login_per_minute": source.login_per_minute,
        "ingest_start_per_minute": source.ingest_start_per_minute,
        "ingest_org_start_per_minute": source.ingest_org_start_per_minute,
        "configured": row is not None,
    }
