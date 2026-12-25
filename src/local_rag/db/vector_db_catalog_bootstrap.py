"""Bootstrap pgvector schema for catalog-provisioned DSNs."""

from __future__ import annotations

from local_rag.db.vector_db_catalog_store import decrypt_vector_db_connection_string
from local_rag.db.vector_db_catalog_types import VectorDbCatalogRow, VectorDbType
from local_rag.logger import log


def bootstrap_pgvector_schema_for_dsn(dsn: str) -> None:
    """Run alembic_vector migrations against a specific pgvector DSN."""
    normalized = (dsn or "").strip()
    if not normalized:
        return
    from local_rag.db.alembic_runner import run_pgvector_alembic_upgrade_for_dsn

    run_pgvector_alembic_upgrade_for_dsn(normalized)
    log.info("[vector_db_catalog] pgvector schema bootstrap completed")


def bootstrap_pgvector_for_catalog_row(row: VectorDbCatalogRow) -> None:
    """Ensure BYOD/vendor pgvector database has kb_chunks schema."""
    if row.db_type != VectorDbType.PGVECTOR:
        return
    dsn = decrypt_vector_db_connection_string(row)
    if not dsn.strip():
        raise RuntimeError("pgvector catalog row has no connection string.")
    bootstrap_pgvector_schema_for_dsn(dsn)
