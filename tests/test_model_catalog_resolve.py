"""Kernel catalog resolution helpers."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from local_rag.compatibility.catalog import get_model_spec, load_catalog
from local_rag.compatibility.types import ModelSpec
from local_rag.db.model_catalog_resolve import resolve_embedding_repo_id


def test_db_catalog_loads_active_rows() -> None:
    with patch("local_rag.db.model_catalog_store.is_model_catalog_enabled", return_value=True):
        with patch(
            "local_rag.db.model_catalog_store.list_catalog_rows",
            return_value=[],
        ):
            from local_rag.compatibility.catalog import clear_catalog_cache

            clear_catalog_cache()
            catalog = load_catalog()
            assert catalog
            assert all(spec.id for spec in catalog.values())


def test_get_model_spec_from_db_row() -> None:
    from local_rag.db.model_catalog_types import ModelCatalogRow, ModelClass, ModelStatus

    row = ModelCatalogRow(
        id="test-id",
        org_id=None,
        repo_id="BAAI/bge-m3",
        display_name="BGE M3",
        model_class=ModelClass.OFFLINE_EMBEDDING,
        status=ModelStatus.ACTIVE,
        download_pct=100,
        error_message=None,
        local_dir="/models/embedding/BAAI__bge-m3",
        base_url=None,
        api_key_enc=None,
        provider_tag=None,
        embedding_dim=1024,
        max_tokens=8192,
        query_style="bge",
        embedding_family="bge",
        tags=(),
        hf_downloads=None,
        hf_likes=None,
        cloud_inference_provider=None,
        cloud_model_id=None,
        compatible_rerankers=(),
        endpoint="/embed",
        recommended_chunk_tokens=1024,
        recommended_overlap_tokens=128,
        rerank_passage_tokens=None,
        min_recommended_ram_gb=8,
        block_on_insufficient_hardware=False,
        tier="curated",
        provider="local",
        role="embedding",
        created_at=None,
        activated_at=None,
        updated_at=None,
    )
    with patch("local_rag.db.model_catalog_store.is_model_catalog_enabled", return_value=True):
        with patch("local_rag.db.model_catalog_store.get_catalog_row_by_repo_id", return_value=row):
            from local_rag.compatibility.catalog import clear_catalog_cache

            clear_catalog_cache()
            spec = get_model_spec("BAAI/bge-m3")
    assert spec is not None
    assert spec.dimensions == 1024


def test_resolve_embedding_uses_manifest_when_set() -> None:
    with patch("local_rag.db.model_catalog_resolve.get_catalog_row_by_repo_id", return_value=None):
        with patch(
            "local_rag.db.model_catalog_resolve.get_active_model",
            side_effect=AssertionError("should not fall back when manifest set"),
        ):
            repo = resolve_embedding_repo_id(
                manifest={"embedding": {"model": "BAAI/bge-small-en-v1.5"}},
            )
    assert repo == "BAAI/bge-small-en-v1.5"
