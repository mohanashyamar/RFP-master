"""Per-org audit log retention helpers."""

from __future__ import annotations

import os

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.logger import log


def default_audit_retention_days() -> int:
    raw = os.getenv("AUDIT_RETENTION_DAYS", "365").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 365


def get_org_audit_retention_days(org_id: str) -> int:
    if not is_postgres_store_enabled():
        return default_audit_retention_days()
    oid = (org_id or "").strip()
    if not oid:
        return default_audit_retention_days()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            "SELECT audit_retention_days FROM organizations WHERE org_id = %s",
            (oid,),
        ).fetchone()
    if row is None or row[0] is None:
        return default_audit_retention_days()
    return max(1, int(row[0]))


def set_org_audit_retention_days(org_id: str, days: int | None) -> int:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for audit retention.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    if days is not None and int(days) < 1:
        raise ValueError("audit_retention_days must be at least 1")
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            "UPDATE organizations SET audit_retention_days = %s WHERE org_id = %s",
            (days, oid),
        )
        conn.commit()
    return get_org_audit_retention_days(oid)


def purge_expired_audit_logs_for_org(org_id: str) -> int:
    if not is_postgres_store_enabled():
        return 0
    oid = (org_id or "").strip()
    if not oid:
        return 0
    days = get_org_audit_retention_days(oid)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            """
            DELETE FROM data_audit_log
            WHERE org_id = %s
              AND event_time < now() - make_interval(days => %s)
            """,
            (oid, days),
        )
        conn.commit()
        deleted = int(cur.rowcount or 0)
    if deleted:
        log.info("Purged expired audit rows org_id=%s deleted=%d retention_days=%d", oid, deleted, days)
    return deleted


def purge_expired_audit_logs_all_orgs() -> dict[str, int]:
    if not is_postgres_store_enabled():
        return {}
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute("SELECT org_id FROM organizations WHERE is_active = true").fetchall()
    totals: dict[str, int] = {}
    for row in rows:
        oid = str(row[0])
        totals[oid] = purge_expired_audit_logs_for_org(oid)
    return totals
