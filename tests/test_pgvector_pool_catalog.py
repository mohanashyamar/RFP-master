"""Pgvector pool cache keyed by catalog row."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.db.pgvector_pool import resolve_pgvector_dsn
from local_rag.db.vector_db_catalog_types import (
    VectorDbCatalogRow,
    VectorDbHosting,
    VectorDbStatus,
    VectorDbType,
)


def _row() -> VectorDbCatalogRow:
    return VectorDbCatalogRow(
        id="cccccccc-cccc-cccc-cccc-cccccccccccc",
        org_id=None,
        db_type=VectorDbType.PGVECTOR,
        hosting=VectorDbHosting.VENDOR,
        status=VectorDbStatus.ACTIVE,
        display_name="vendor pg",
        endpoint=None,
        port=None,
        api_key_enc=None,
        connection_string_enc="enc",
        collection_name=None,
        extra_config={"table": "kb_chunks"},
        is_default=True,
        error_message=None,
        created_at=None,
        activated_at=None,
        updated_at=None,
    )


def test_resolve_pgvector_dsn_prefers_catalog(monkeypatch) -> None:
    monkeypatch.delenv("PGVECTOR_DSN", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with patch(
        "local_rag.db.vector_db_catalog_resolve.resolve_pgvector_dsn_from_catalog",
        return_value="postgresql://catalog/ds",
    ):
        assert resolve_pgvector_dsn() == "postgresql://catalog/ds"
