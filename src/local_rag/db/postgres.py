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


def _is_production_env() -> bool:
    raw = (
        os.getenv("ENV")
        or os.getenv("APP_ENV")
        or os.getenv("ENVIRONMENT")
        or ""
    ).strip().lower()
    return raw in {"prod", "production"}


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
def get_postgres_connection(
    *,
    bypass_rls: bool = False,
    org_id: str | None = None,
) -> Generator[Any, None, None]:
    """Borrow a connection from the shared pool."""
    from local_rag.db.rls import (
        RLSAwareConnection,
        configure_connection_rls,
        is_postgres_rls_enabled,
        reset_connection_rls,
    )

    pool = _get_pool()
    with pool.connection() as conn:
        try:
            if org_id is not None:
                configure_connection_rls(conn, bypass_rls=bypass_rls, org_id=org_id)
            else:
                configure_connection_rls(conn, bypass_rls=bypass_rls)
            yield RLSAwareConnection(conn) if (is_postgres_rls_enabled() and not bypass_rls) else conn
        finally:
            reset_connection_rls(conn)


def is_alembic_schema_applied(conn: Any) -> bool:
    """True when Alembic has created the base schema (required before incremental DDL)."""
    row = conn.execute(
        "SELECT to_regclass('public.alembic_version') IS NOT NULL AS applied"
    ).fetchone()
    return bool(row and row[0])


def get_session_role_privileges(conn: Any) -> tuple[str, bool, bool]:
    """Return (session_user, rolsuper, rolbypassrls) for the pool's login role."""
    row = conn.execute(
        """
        SELECT session_user::text, r.rolsuper, r.rolbypassrls
        FROM pg_roles r
        WHERE r.rolname = session_user
        """
    ).fetchone()
    if not row:
        return ("", False, False)
    return (str(row[0] or ""), bool(row[1]), bool(row[2]))


def check_runtime_role_security(conn: Any) -> bool:
    """Warn (or fail if strict mode enabled) when the runtime pool uses SUPERUSER/BYPASSRLS."""
    role_name, is_super, is_bypass = get_session_role_privileges(conn)
    if not (is_super or is_bypass):
        return True
    msg = (
        f"[security] Postgres runtime pool role {role_name!r} has elevated privileges "
        f"(rolsuper={is_super}, rolbypassrls={is_bypass}). "
        "Use the non-superuser smartd_runtime role in DATABASE_URL and reserve "
        "superuser credentials for DATABASE_URL_ADMIN (Alembic migrations)."
    )
    strict = os.getenv("POSTGRES_REQUIRE_NON_SUPERUSER_RUNTIME", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if strict and _is_production_env():
        log.error(msg)
        raise RuntimeError(msg)
    log.warning(msg)
    return False


def ensure_schema(conn: Any) -> None:
    """Run one-time startup migrations/checks per process (idempotent).

    When connected as a non-superuser runtime role (e.g. smartd_runtime),
    skips RESET ROLE and DDL/GRANT statements (which are owned by Alembic
    migration 046 via DATABASE_URL_ADMIN) and runs DML-only data checks
    under smartd_admin.
    """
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
        from local_rag.db.migrate_legacy import (
            migrate_env_api_keys_to_postgres,
            migrate_legacy_api_keys,
            migrate_legacy_workspace_nodes,
        )
        from local_rag.db.project_org_repair import repair_project_org_ids
        from local_rag.db.rls import configure_connection_rls, get_connection_rls_context

        # Preserve caller's RLS scope so a tenant-scoped connection is never
        # silently elevated to smartd_admin (BYPASSRLS) after schema init.
        prior_rls = get_connection_rls_context(conn)
        _role_name, is_superuser, _is_bypass = get_session_role_privileges(conn)
        check_runtime_role_security(conn)

        if is_superuser:
            # Admin/superuser login (dev or legacy deploy): can run RESET ROLE + grants.
            conn.execute("RESET ROLE")
            migrate_legacy_api_keys(conn)
            migrate_legacy_workspace_nodes(conn)
            migrate_env_api_keys_to_postgres(conn)
            repair_project_org_ids(conn)
            conn.commit()
            grant_runtime_roles(conn)
            conn.commit()
        else:
            # Non-superuser runtime role (smartd_runtime): never RESET ROLE or run
            # table-owner GRANT/ALTER DEFAULT PRIVILEGES (managed by Alembic 046).
            configure_connection_rls(conn, bypass_rls=True)
            migrate_legacy_api_keys(conn)
            migrate_legacy_workspace_nodes(conn)
            migrate_env_api_keys_to_postgres(conn)
            repair_project_org_ids(conn)
            conn.commit()

        if prior_rls is not None:
            configure_connection_rls(conn, bypass_rls=prior_rls[0], org_id=prior_rls[1])
        else:
            configure_connection_rls(conn, bypass_rls=False)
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
