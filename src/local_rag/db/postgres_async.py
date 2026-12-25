"""Async psycopg connection pool for management DB."""

from __future__ import annotations

import asyncio
import threading
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from local_rag.db.postgres import (
    _database_url,
    _pool_max_size,
    _pool_min_size,
    ensure_schema,
    is_postgres_store_enabled,
)
from local_rag.logger import log

_async_pool: Any = None
_async_pool_lock = threading.Lock()
_async_schema_ready = False
_async_schema_lock = threading.Lock()


def _get_async_pool() -> Any:
    global _async_pool
    if _async_pool is not None:
        return _async_pool
    with _async_pool_lock:
        if _async_pool is not None:
            return _async_pool
        from psycopg_pool import AsyncConnectionPool

        _async_pool = AsyncConnectionPool(
            conninfo=_database_url(),
            min_size=_pool_min_size(),
            max_size=_pool_max_size(),
            open=False,
        )
        return _async_pool


@asynccontextmanager
async def get_async_postgres_connection(
    *,
    bypass_rls: bool = False,
    org_id: str | None = None,
) -> AsyncGenerator[Any, None]:
    """Borrow an async connection from the management Postgres pool."""
    from local_rag.db.rls import configure_connection_rls_async, reset_connection_rls_async

    pool = _get_async_pool()
    if pool.closed:
        await pool.open()
    async with pool.connection() as conn:
        try:
            if org_id is not None:
                await configure_connection_rls_async(conn, bypass_rls=bypass_rls, org_id=org_id)
            else:
                await configure_connection_rls_async(conn, bypass_rls=bypass_rls)
            yield conn
        finally:
            await reset_connection_rls_async(conn)


async def ensure_schema_async() -> None:
    """Ensure DDL via sync pool (async connections cannot run sync ensure_schema)."""
    global _async_schema_ready
    if _async_schema_ready:
        return
    from local_rag.db import postgres as sync_postgres

    if sync_postgres._schema_ready:
        _async_schema_ready = True
        return
    with _async_schema_lock:
        if _async_schema_ready:
            return

        def _ensure() -> None:
            with sync_postgres.get_postgres_connection(bypass_rls=True) as conn:
                ensure_schema(conn)

        await asyncio.to_thread(_ensure)
        _async_schema_ready = True


async def init_async_postgres_at_startup() -> None:
    """Open async pool when postgres store is enabled."""
    if not is_postgres_store_enabled():
        return
    log.info(
        "[db] Initializing async Postgres pool pool_min=%d pool_max=%d",
        _pool_min_size(),
        _pool_max_size(),
    )
    pool = _get_async_pool()
    await pool.open()
    await ensure_schema_async()


async def close_async_postgres_pool() -> None:
    global _async_pool, _async_schema_ready
    with _async_pool_lock:
        if _async_pool is not None:
            log.info("[db] Closing async Postgres pool")
            await _async_pool.close()
            _async_pool = None
    with _async_schema_lock:
        _async_schema_ready = False
