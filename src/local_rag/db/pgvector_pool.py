"""Dedicated connection pool for pgvector data plane (PGVECTOR_DSN)."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from typing import Any, Generator

from local_rag.logger import log

_pool: Any = None
_pool_lock = threading.Lock()


def resolve_pgvector_dsn() -> str:
    """Return vector-store DSN from manifest connection or PGVECTOR_DSN."""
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


def is_pgvector_dsn_configured() -> bool:
    return bool(resolve_pgvector_dsn())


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


def _get_pool() -> Any:
    global _pool
    if _pool is not None:
        return _pool
    with _pool_lock:
        if _pool is not None:
            return _pool
        dsn = resolve_pgvector_dsn()
        if not dsn:
            raise RuntimeError("PGVECTOR_DSN is required for pgvector dense storage")
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(
            conninfo=dsn,
            min_size=_pool_min_size(),
            max_size=_pool_max_size(),
            open=True,
        )
        return _pool


@contextmanager
def get_pgvector_connection(*, bypass_rls: bool = False) -> Generator[Any, None, None]:
    """Borrow a connection from the pgvector pool with optional RLS session wiring."""
    from local_rag.db.rls import configure_connection_rls, reset_connection_rls

    pool = _get_pool()
    with pool.connection() as conn:
        try:
            configure_connection_rls(conn, bypass_rls=bypass_rls)
            yield conn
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
    global _pool
    with _pool_lock:
        if _pool is not None:
            log.info("[db] Closing pgvector pool")
            _pool.close()
            _pool = None
