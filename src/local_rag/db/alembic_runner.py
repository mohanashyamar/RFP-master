"""Run Alembic migrations when postgres store is enabled."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log

_MIGRATION_LOCK_KEY = 87201401


def _migration_dsn() -> str:
    return (
        os.getenv("DATABASE_URL_ADMIN", "").strip()
        or os.getenv("DATABASE_MIGRATION_URL", "").strip()
        or os.getenv("DATABASE_URL", "").strip()
    )


@contextmanager
def _alembic_advisory_lock(dsn: str | None = None) -> Iterator[None]:
    """Serialize Alembic across API replicas. The lock lasts for this connection."""
    resolved = (dsn or "").strip() or _migration_dsn()
    if not resolved:
        raise RuntimeError("DATABASE_URL is required to lock database migrations.")
    import psycopg

    with psycopg.connect(resolved) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_LOCK_KEY,))
        try:
            yield
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_LOCK_KEY,))


def _regrant_runtime_roles(dsn: str) -> None:
    """Restore runtime grants after migrations create or replace tables."""
    resolved = (dsn or "").strip()
    if not resolved:
        raise RuntimeError("DATABASE_URL is required to grant runtime roles.")
    import psycopg

    from local_rag.db.postgres import grant_runtime_roles

    with psycopg.connect(resolved) as conn:
        grant_runtime_roles(conn)
        conn.commit()


def run_alembic_upgrade() -> None:
    if not is_postgres_store_enabled():
        return
    if os.getenv("ALEMBIC_SKIP", "").strip().lower() in {"1", "true", "yes"}:
        log.info("ALEMBIC_SKIP set; skipping database migrations.")
        return
    try:
        from alembic import command
        from alembic.config import Config
    except ImportError as exc:
        raise RuntimeError("alembic is required to migrate the Postgres project store.") from exc
    root = Path(__file__).resolve().parents[3]
    ini_path = root / "alembic.ini"
    if not ini_path.is_file():
        raise RuntimeError(f"alembic.ini not found at {ini_path}")
    cfg = Config(str(ini_path))
    cfg.set_main_option("script_location", str(root / "alembic"))
    with _alembic_advisory_lock():
        command.upgrade(cfg, "head")
        _regrant_runtime_roles(_migration_dsn())
    log.info("Alembic upgrade to head completed.")


def run_pgvector_alembic_upgrade() -> None:
    from local_rag.db.pgvector_pool import is_pgvector_dsn_configured, resolve_pgvector_dsn

    if not is_pgvector_dsn_configured():
        return
    run_pgvector_alembic_upgrade_for_dsn(resolve_pgvector_dsn())


def _sqlalchemy_url_for_dsn(dsn: str) -> str:
    from alembic_vector.dsn import sqlalchemy_url_for_dsn

    return sqlalchemy_url_for_dsn(dsn)


def run_pgvector_alembic_upgrade_for_dsn(dsn: str) -> None:
    """Run alembic_vector against an explicit DSN (BYOD org databases)."""
    normalized = (dsn or "").strip()
    if not normalized:
        return
    if os.getenv("ALEMBIC_SKIP", "").strip().lower() in {"1", "true", "yes"}:
        log.info("ALEMBIC_SKIP set; skipping pgvector migrations for explicit DSN.")
        return
    try:
        from alembic import command
        from alembic.config import Config
    except ImportError as exc:
        raise RuntimeError("alembic is required to migrate the pgvector schema.") from exc
    root = Path(__file__).resolve().parents[3]
    ini_path = root / "alembic_vector.ini"
    if not ini_path.is_file():
        raise RuntimeError(f"alembic_vector.ini not found at {ini_path}")
    cfg = Config(str(ini_path))
    cfg.set_main_option("script_location", str(root / "alembic_vector"))
    cfg.set_main_option("sqlalchemy.url", _sqlalchemy_url_for_dsn(normalized))
    with _alembic_advisory_lock(normalized):
        command.upgrade(cfg, "head")
        _regrant_runtime_roles(normalized)
    log.info("Alembic pgvector upgrade to head completed for explicit DSN.")
