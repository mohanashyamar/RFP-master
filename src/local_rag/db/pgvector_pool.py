"""Dedicated connection pool for pgvector data plane (PGVECTOR_DSN)."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from typing import Any, Generator

from local_rag.logger import log

_pools: dict[str, Any] = {}
_pool_lock = threading.Lock()


def resolve_pgvector_dsn(*, org_id: str | None = None) -> str:
    """Return vector-store DSN from catalog, manifest connection, or PGVECTOR_DSN."""
    from local_rag.db.vector_db_catalog_resolve import resolve_pgvector_dsn_from_catalog

    catalog_dsn = resolve_pgvector_dsn_from_catalog(org_id)
    if catalog_dsn:
        return catalog_dsn
    try:
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
        if manifest is not None:
            index = getattr(manifest, "index", None)
            if isinstance(index, dict):
                connection = index.get("connection") or {}
                if isinstance(connection, dict):
                    env_key = str(connection.get("dsn_env") or "PGVECTOR_DSN").strip()
                    dsn = os.getenv(env_key, "").strip()
                    if dsn:
                        return dsn
    except Exception:
        pass
    return os.getenv("PGVECTOR_DSN", "").strip() or os.getenv("DATABASE_URL", "").strip()


def is_pgvector_dsn_configured(*, org_id: str | None = None) -> bool:
    return bool(resolve_pgvector_dsn(org_id=org_id))


def _pool_min_size() -> int:
    raw = os.getenv("PGVECTOR_POOL_MIN_SIZE", os.getenv("POSTGRES_POOL_MIN_SIZE", "1")).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 1


def _pool_max_size() -> int:
    raw = os.getenv("PGVECTOR_POOL_MAX_SIZE", os.getenv("POSTGRES_POOL_MAX_SIZE", "10")).strip()
    try:
        return max(_pool_min_size(), int(raw))
    except ValueError:
        return 10


def _get_pool(*, org_id: str | None = None) -> Any:
    from local_rag.db.vector_db_catalog_resolve import catalog_pool_key

    key = catalog_pool_key(org_id)
    cached = _pools.get(key)
    if cached is not None:
        return cached
    with _pool_lock:
        cached = _pools.get(key)
        if cached is not None:
            return cached
        dsn = resolve_pgvector_dsn(org_id=org_id)
        if not dsn:
            raise RuntimeError("PGVECTOR_DSN is required for pgvector dense storage")
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            conninfo=dsn,
            min_size=_pool_min_size(),
            max_size=_pool_max_size(),
            open=True,
        )
        _pools[key] = pool
        return pool


@contextmanager
def get_pgvector_connection(*, bypass_rls: bool = False, org_id: str | None = None) -> Generator[Any, None, None]:
    """Borrow a connection from the pgvector pool with optional RLS session wiring."""
    from local_rag.db.rls import (
        RLSAwareConnection,
        configure_connection_rls,
        is_postgres_rls_enabled,
        reset_connection_rls,
    )
    from local_rag.org.context import get_active_org_id

    oid = org_id if org_id is not None else get_active_org_id()
    pool = _get_pool(org_id=oid)
    with pool.connection() as conn:
        try:
            configure_connection_rls(conn, bypass_rls=bypass_rls, org_id=oid)
            yield RLSAwareConnection(conn) if (is_postgres_rls_enabled() and not bypass_rls) else conn
        finally:
            reset_connection_rls(conn)


def init_pgvector_at_startup() -> None:
    """Open pgvector pool when PGVECTOR_DSN (or manifest DSN env) is configured."""
    if not is_pgvector_dsn_configured():
        return
    min_size = _pool_min_size()
    max_size = _pool_max_size()
    log.info("[db] Initializing pgvector pool  pool_min=%d pool_max=%d", min_size, max_size)
    try:
        _get_pool()
    except Exception as exc:
        log.error("[db] pgvector pool init failed: %s", exc)
        raise


def close_pgvector_pool() -> None:
    global _pools
    with _pool_lock:
        for key, pool in _pools.items():
            log.info("[db] Closing pgvector pool key=%s", key)
            pool.close()
        _pools = {}


def reset_pgvector_pool_for_catalog(catalog_id: str) -> None:
    """Close pool cached for a catalog row (after credential update)."""
    key = f"catalog:{catalog_id}"
    with _pool_lock:
        pool = _pools.pop(key, None)
    if pool is not None:
        log.info("[db] Reset pgvector pool for catalog id=%s", catalog_id)
        pool.close()
