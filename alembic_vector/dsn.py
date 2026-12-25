"""Resolve the pgvector Alembic URL without importing the application package."""

from __future__ import annotations


def sqlalchemy_url_for_dsn(dsn: str) -> str:
    url = dsn.strip()
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url.replace("%", "%%")


def vector_migration_url(configured_url: str, *, pgvector_dsn: str, database_url: str) -> str:
    """Keep an explicit Alembic URL. Fall back to env only for the ini placeholder."""
    configured = (configured_url or "").strip()
    if configured and not configured.startswith("driver://"):
        return configured
    dsn = (pgvector_dsn or "").strip() or (database_url or "").strip()
    if not dsn:
        return configured
    return sqlalchemy_url_for_dsn(dsn)
