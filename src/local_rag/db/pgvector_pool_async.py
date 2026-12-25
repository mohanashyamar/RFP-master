"""Async connection pool for pgvector data plane (PGVECTOR_DSN)."""

from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from local_rag.db.pgvector_pool import (
    _pool_max_size,
    _pool_min_size,
    is_pgvector_dsn_configured,
    resolve_pgvector_dsn,
)
from local_rag.logger import log

_async_pools: dict[str, Any] = {}
_async_pool_lock = threading.Lock()


def _get_async_pool(*, org_id: str | None = None) -> Any:
    from local_rag.db.vector_db_catalog_resolve import catalog_pool_key

    key = catalog_pool_key(org_id)
    cached = _async_pools.get(key)
    if cached is not None:
        return cached
    with _async_pool_lock:
        cached = _async_pools.get(key)
        if cached is not None:
            return cached
        dsn = resolve_pgvector_dsn(org_id=org_id)
        if not dsn:
            raise RuntimeError("PGVECTOR_DSN is required for pgvector dense storage")
        from psycopg_pool import AsyncConnectionPool

        pool = AsyncConnectionPool(
            conninfo=dsn,
            min_size=_pool_min_size(),
            max_size=_pool_max_size(),
            open=False,
        )
        _async_pools[key] = pool
        return pool


@asynccontextmanager
async def get_async_pgvector_connection(*, bypass_rls: bool = False, org_id: str | None = None) -> AsyncGenerator[Any, None]:
    """Borrow async pgvector pool connection with optional RLS wiring."""
    from local_rag.db.rls import configure_connection_rls_async, reset_connection_rls_async
    from local_rag.org.context import get_active_org_id

    oid = org_id if org_id is not None else get_active_org_id()
    pool = _get_async_pool(org_id=oid)
    if pool.closed:
        await pool.open()
    async with pool.connection() as conn:
        try:
            await configure_connection_rls_async(conn, bypass_rls=bypass_rls, org_id=oid)
            yield conn
        finally:
            await reset_connection_rls_async(conn)


async def init_async_pgvector_at_startup() -> None:
    if not is_pgvector_dsn_configured():
        return
    log.info(
        "[db] Initializing async pgvector pool pool_min=%d pool_max=%d",
        _pool_min_size(),
        _pool_max_size(),
    )
    pool = _get_async_pool()
    await pool.open()


async def close_async_pgvector_pool() -> None:
    global _async_pools
    with _async_pool_lock:
        for key, pool in _async_pools.items():
            log.info("[db] Closing async pgvector pool key=%s", key)
            await pool.close()
        _async_pools = {}
