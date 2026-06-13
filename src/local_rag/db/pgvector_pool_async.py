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

_async_pool: Any = None
_async_pool_lock = threading.Lock()


def _get_async_pool() -> Any:
    global _async_pool
    if _async_pool is not None:
        return _async_pool
    with _async_pool_lock:
        if _async_pool is not None:
            return _async_pool
        dsn = resolve_pgvector_dsn()
        if not dsn:
            raise RuntimeError("PGVECTOR_DSN is required for pgvector dense storage")
        from psycopg_pool import AsyncConnectionPool

        _async_pool = AsyncConnectionPool(
            conninfo=dsn,
            min_size=_pool_min_size(),
            max_size=_pool_max_size(),
            open=False,
        )
        return _async_pool


@asynccontextmanager
async def get_async_pgvector_connection(*, bypass_rls: bool = False) -> AsyncGenerator[Any, None]:
    """Borrow async pgvector pool connection with optional RLS wiring."""
    from local_rag.db.rls import configure_connection_rls_async, reset_connection_rls_async

    pool = _get_async_pool()
    if pool.closed:
        await pool.open()
    async with pool.connection() as conn:
        try:
            await configure_connection_rls_async(conn, bypass_rls=bypass_rls)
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
    global _async_pool
    with _async_pool_lock:
        if _async_pool is not None:
            log.info("[db] Closing async pgvector pool")
            await _async_pool.close()
            _async_pool = None
