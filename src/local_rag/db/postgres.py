"""Shared psycopg connection pool and one-time schema ensure."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from typing import Any, Generator

from local_rag.logger import log

_pool: Any = None
_pool_lock = threading.Lock()
_schema_ready = False
_schema_lock = threading.Lock()


def is_postgres_store_enabled() -> bool:
    return (
        os.getenv("PROJECT_STORE", "").strip().lower() == "postgres"
        and bool(os.getenv("DATABASE_URL", "").strip())
    )


def _database_url() -> str:
    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        raise RuntimeError("DATABASE_URL is required when PROJECT_STORE=postgres")
    return dsn


def _pool_min_size() -> int:
    raw = os.getenv("POSTGRES_POOL_MIN_SIZE", "1").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 1


def _pool_max_size() -> int:
    raw = os.getenv("POSTGRES_POOL_MAX_SIZE", "10").strip()
    try:
        return max(_pool_min_size(), int(raw))
    except ValueError:
        return 10


def _get_pool() -> Any:
    global _pool
    if _pool is not None:
        return _pool
    with _pool_lock:
        if _pool is not None:
            return _pool
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(
            conninfo=_database_url(),
            min_size=_pool_min_size(),
            max_size=_pool_max_size(),
            open=True,
        )
        return _pool


@contextmanager
def get_postgres_connection(*, bypass_rls: bool = False) -> Generator[Any, None, None]:
    """Borrow a connection from the shared pool."""
    from local_rag.db.rls import configure_connection_rls, reset_connection_rls

    pool = _get_pool()
    with pool.connection() as conn:
        try:
            configure_connection_rls(conn, bypass_rls=bypass_rls)
            yield conn
        finally:
            reset_connection_rls(conn)


def is_alembic_schema_applied(conn: Any) -> bool:
    """True when Alembic has created the base schema (required before incremental DDL)."""
    row = conn.execute(
        "SELECT to_regclass('public.alembic_version') IS NOT NULL AS applied"
    ).fetchone()
    return bool(row and row[0])


def ensure_schema(conn: Any) -> None:
    """Run DDL once per process (idempotent)."""
    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock:
        if _schema_ready:
            return
        if not is_alembic_schema_applied(conn):
            raise RuntimeError(
                "Postgres schema is not migrated. Run Alembic before using the project store."
            )
        from local_rag.db.project_org_repair import repair_project_org_ids
        from local_rag.db.rls import configure_connection_rls
        from local_rag.db.migrate_legacy import (
            migrate_env_api_keys_to_postgres,
            migrate_legacy_api_keys,
            migrate_legacy_workspace_nodes,
        )

        # Schema changes must run as the connecting role. The RLS admin role
        # has DML grants only and cannot alter tables it does not own.
        # Alembic is the schema source of truth; do not replay schema_sql DDL here.
        conn.execute("RESET ROLE")
        migrate_legacy_api_keys(conn)
        migrate_legacy_workspace_nodes(conn)
        migrate_env_api_keys_to_postgres(conn)
        repair_project_org_ids(conn)
        conn.commit()
        grant_runtime_roles(conn)
        conn.commit()
        configure_connection_rls(conn, bypass_rls=True)
        _schema_ready = True


def grant_runtime_roles(conn: Any) -> None:
    """Grant DML on tables created after the original RLS migration."""
    row = conn.execute(
        """
        SELECT COUNT(*) FROM pg_roles
        WHERE rolname IN ('smartd_app', 'smartd_admin')
        """
    ).fetchone()
    if row is None or int(row[0]) != 2:
        raise RuntimeError("Postgres runtime roles smartd_app and smartd_admin are required.")
    conn.execute("GRANT USAGE ON SCHEMA public TO smartd_app, smartd_admin")
    conn.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO smartd_app, smartd_admin"
    )
    conn.execute(
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO smartd_app, smartd_admin"
    )
    conn.execute(
        """
        ALTER DEFAULT PRIVILEGES IN SCHEMA public
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO smartd_app, smartd_admin
        """
    )
    conn.execute(
        """
        ALTER DEFAULT PRIVILEGES IN SCHEMA public
            GRANT USAGE, SELECT ON SEQUENCES TO smartd_app, smartd_admin
        """
    )


def init_postgres_at_startup() -> None:
    """Open pool and ensure schema when postgres store is enabled."""
    if not is_postgres_store_enabled():
        return
    min_size = _pool_min_size()
    max_size = _pool_max_size()
    log.info("[db] Initializing Postgres pool  pool_min=%d pool_max=%d", min_size, max_size)
    try:
        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            if not is_alembic_schema_applied(conn):
                raise RuntimeError(
                    "Postgres schema is not migrated. Run Alembic before starting the API."
                )
    except Exception as exc:
        log.error("[db] Postgres pool init failed: %s", exc)
        raise


def close_postgres_pool() -> None:
    """Close pool on application shutdown."""
    global _pool, _schema_ready
    with _pool_lock:
        if _pool is not None:
            log.info("[db] Closing Postgres pool")
            _pool.close()
            _pool = None
    with _schema_lock:
        _schema_ready = False
