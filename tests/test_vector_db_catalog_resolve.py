"""Resolver tests for vector DB catalog integration."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from local_rag.db.vector_db_catalog_types import (
    VectorDbCatalogRow,
    VectorDbHosting,
    VectorDbStatus,
    VectorDbType,
)
from local_rag.index.vector_engine import resolve_active_vector_backend


def _row(db_type: VectorDbType) -> VectorDbCatalogRow:
    return VectorDbCatalogRow(
        id="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        org_id=None,
        db_type=db_type,
        hosting=VectorDbHosting.VENDOR,
        status=VectorDbStatus.ACTIVE,
        display_name="vendor",
        endpoint="http://qdrant:6333",
        port=None,
        api_key_enc=None,
        connection_string_enc=None,
        collection_name="kb",
        extra_config={},
        is_default=True,
        error_message=None,
        created_at=None,
        activated_at=None,
        updated_at=None,
    )


def test_resolve_active_vector_backend_uses_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ACTIVE_VECTOR_BACKEND", raising=False)
    with patch("local_rag.db.vector_db_catalog_resolve.resolve_catalog_db_type", return_value="qdrant"):
        with patch(
            "local_rag.db.vector_backend_config_store.resolve_org_vector_backend",
            return_value=None,
        ):
            assert resolve_active_vector_backend(None, org_id="org-1") == "qdrant"


def test_resolve_pgvector_dsn_from_catalog() -> None:
    base = _row(VectorDbType.PGVECTOR)
    row = VectorDbCatalogRow(
        id=base.id,
        org_id=base.org_id,
        db_type=base.db_type,
        hosting=base.hosting,
        status=base.status,
        display_name=base.display_name,
        endpoint=base.endpoint,
        port=base.port,
        api_key_enc=base.api_key_enc,
        connection_string_enc="enc",
        collection_name=base.collection_name,
        extra_config=base.extra_config,
        is_default=base.is_default,
        error_message=base.error_message,
        created_at=base.created_at,
        activated_at=base.activated_at,
        updated_at=base.updated_at,
    )
    with patch(
        "local_rag.db.vector_db_catalog_resolve.resolve_active_vector_db_config",
        return_value=row,
    ):
        with patch(
            "local_rag.db.vector_db_catalog_resolve.decrypt_vector_db_connection_string",
            return_value="postgresql://x/y",
        ):
            from local_rag.db.vector_db_catalog_resolve import resolve_pgvector_dsn_from_catalog

            assert resolve_pgvector_dsn_from_catalog("org-1") == "postgresql://x/y"


def test_catalog_pool_key_uses_catalog_id() -> None:
    from local_rag.db.vector_db_catalog_resolve import catalog_pool_key

    row = _row(VectorDbType.PGVECTOR)
    with patch("local_rag.db.vector_db_catalog_resolve.resolve_active_vector_db_config", return_value=row):
        assert catalog_pool_key() == f"catalog:{row.id}"
