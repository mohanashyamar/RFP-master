"""Cross-replica ownership for one org vector migration."""

from __future__ import annotations

import os
from typing import Any

from local_rag.logger import log


def acquire_org_migration_lock(org_id: str) -> Any:
    """Take a session advisory lock for this org. Caller must close the connection."""
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    dsn = (
        os.getenv("DATABASE_URL_ADMIN", "").strip()
        or os.getenv("DATABASE_URL", "").strip()
    )
    if not dsn:
        raise RuntimeError("DATABASE_URL is required to lock a vector migration.")
    import psycopg

    conn = psycopg.connect(dsn)
    conn.autocommit = True
    row = conn.execute(
        "SELECT pg_try_advisory_lock(hashtext(%s))",
        (f"vector-migration:{oid}",),
    ).fetchone()
    if row is None or not bool(row[0]):
        conn.close()
        raise RuntimeError(f"A vector migration is already running for organization {oid}.")
    log.info("[vector_migration] lock acquired org_id=%s", oid)
    return conn


def release_org_migration_lock(conn: Any, org_id: str) -> None:
    if conn is None:
        return
    try:
        conn.execute(
            "SELECT pg_advisory_unlock(hashtext(%s))",
            (f"vector-migration:{org_id}",),
        )
    finally:
        conn.close()
