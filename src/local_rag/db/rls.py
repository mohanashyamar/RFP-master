"""Postgres row-level security session helpers."""

from __future__ import annotations

import os
from typing import Any

from local_rag.org.context import get_active_org_id

RLS_ORG_SETTING = "app.current_org_id"
SMARTD_APP_ROLE = "smartd_app"
SMARTD_ADMIN_ROLE = "smartd_admin"


def is_postgres_rls_enabled() -> bool:
    if os.getenv("POSTGRES_RLS_ENABLED", "").strip().lower() in {"0", "false", "no"}:
        return False
    return os.getenv("PROJECT_STORE", "").strip().lower() == "postgres"


def configure_connection_rls(conn: Any, *, bypass_rls: bool) -> None:
    """Apply per-connection role and tenant setting for RLS policies."""
    if not is_postgres_rls_enabled():
        return
    if bypass_rls:
        conn.execute(f"SET LOCAL ROLE {SMARTD_ADMIN_ROLE}")
        return
    conn.execute(f"SET LOCAL ROLE {SMARTD_APP_ROLE}")
    org_id = (get_active_org_id() or "").strip()
    conn.execute(
        "SELECT set_config(%s, %s, true)",
        (RLS_ORG_SETTING, org_id),
    )


def reset_connection_rls(conn: Any) -> None:
    if not is_postgres_rls_enabled():
        return
    conn.execute("RESET ROLE")


async def configure_connection_rls_async(conn: Any, *, bypass_rls: bool) -> None:
    """Apply per-connection role and tenant setting for async psycopg connections."""
    if not is_postgres_rls_enabled():
        return
    if bypass_rls:
        await conn.execute(f"SET LOCAL ROLE {SMARTD_ADMIN_ROLE}")
        return
    await conn.execute(f"SET LOCAL ROLE {SMARTD_APP_ROLE}")
    org_id = (get_active_org_id() or "").strip()
    await conn.execute(
        "SELECT set_config(%s, %s, true)",
        (RLS_ORG_SETTING, org_id),
    )


async def reset_connection_rls_async(conn: Any) -> None:
    if not is_postgres_rls_enabled():
        return
    await conn.execute("RESET ROLE")
