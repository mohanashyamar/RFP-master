"""Tests for pgvector schema bootstrap on catalog provision."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.db.vector_db_catalog_bootstrap import bootstrap_pgvector_for_catalog_row
from local_rag.db.vector_db_catalog_types import (
    VectorDbCatalogRow,
    VectorDbHosting,
    VectorDbStatus,
    VectorDbType,
)


def _pg_row() -> VectorDbCatalogRow:
    return VectorDbCatalogRow(
        id="dddddddd-dddd-dddd-dddd-dddddddddddd",
        org_id="org-1",
        db_type=VectorDbType.PGVECTOR,
        hosting=VectorDbHosting.BYOD,
        status=VectorDbStatus.ACTIVE,
        display_name="BYOD pg",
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


def test_bootstrap_pgvector_for_catalog_row_runs_alembic() -> None:
    with patch(
        "local_rag.db.vector_db_catalog_bootstrap.decrypt_vector_db_connection_string",
        return_value="postgresql://byod/db",
    ):
        with patch(
            "local_rag.db.alembic_runner.run_pgvector_alembic_upgrade_for_dsn",
        ) as mock_upgrade:
            bootstrap_pgvector_for_catalog_row(_pg_row())
            mock_upgrade.assert_called_once_with("postgresql://byod/db")


def test_bootstrap_skips_non_pgvector() -> None:
    row = VectorDbCatalogRow(
        id="eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
        org_id="org-1",
        db_type=VectorDbType.QDRANT,
        hosting=VectorDbHosting.BYOD,
        status=VectorDbStatus.ACTIVE,
        display_name="qdrant",
        endpoint="http://q:6333",
        port=None,
        api_key_enc=None,
        connection_string_enc=None,
        collection_name=None,
        extra_config={},
        is_default=True,
        error_message=None,
        created_at=None,
        activated_at=None,
        updated_at=None,
    )
    with patch("local_rag.db.alembic_runner.run_pgvector_alembic_upgrade_for_dsn") as mock_upgrade:
        bootstrap_pgvector_for_catalog_row(row)
        mock_upgrade.assert_not_called()
