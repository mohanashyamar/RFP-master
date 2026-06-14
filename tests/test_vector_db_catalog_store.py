"""Unit tests for vector DB catalog types and service payloads."""

from __future__ import annotations

from api.services import vector_db_catalog_service as svc
from local_rag.db.vector_db_catalog_types import (
    VectorDbCatalogRow,
    VectorDbHosting,
    VectorDbStatus,
    VectorDbType,
)


def _sample_row(*, org_id: str | None = None) -> VectorDbCatalogRow:
    return VectorDbCatalogRow(
        id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        org_id=org_id,
        db_type=VectorDbType.PGVECTOR,
        hosting=VectorDbHosting.VENDOR,
        status=VectorDbStatus.ACTIVE,
        display_name="Platform pgvector",
        endpoint=None,
        port=None,
        api_key_enc=None,
        connection_string_enc="enc-dsn",
        collection_name=None,
        extra_config={"table": "kb_chunks"},
        is_default=True,
        error_message=None,
        created_at=None,
        activated_at=None,
        updated_at=None,
    )


def test_admin_row_payload_excludes_secrets() -> None:
    payload = svc.admin_row_payload(_sample_row())
    assert payload["db_type"] == "pgvector"
    assert payload["has_connection_string"] is True
    assert "connection_string_enc" not in payload
    assert "api_key_enc" not in payload


def test_org_row_payload_is_safe() -> None:
    payload = svc.org_row_payload(_sample_row(org_id="org-a"))
    assert payload["connected"] is True
    assert "connection_string_enc" not in payload
