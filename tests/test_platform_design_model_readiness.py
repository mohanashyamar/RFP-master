"""Platform design model readiness validation."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import patch

import pytest

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.db.model_catalog_types import ModelCatalogRow, ModelClass, ModelStatus
from local_rag.design.model_readiness import validate_platform_model_readiness
from local_rag.design.schema import PlatformDesign


def _row(
    *,
    repo_id: str,
    model_class: ModelClass,
    status: ModelStatus = ModelStatus.ACTIVE,
    download_pct: int = 100,
) -> ModelCatalogRow:
    return ModelCatalogRow(
        id="11111111-1111-1111-1111-111111111111",
        org_id=None,
        repo_id=repo_id,
        display_name=repo_id,
        model_class=model_class,
        status=status,
        download_pct=download_pct,
        error_message=None,
        local_dir=f"/models/{repo_id.replace('/', '__')}",
        base_url=None,
        api_key_enc=None,
        provider_tag=None,
        embedding_dim=768,
        max_tokens=512,
        query_style="bge",
        embedding_family="bge",
        tags=(),
        hf_downloads=None,
        hf_likes=None,
        cloud_inference_provider=None,
        cloud_model_id=None,
        compatible_rerankers=(),
        endpoint="/embed",
        recommended_chunk_tokens=512,
        recommended_overlap_tokens=64,
        rerank_passage_tokens=512,
        min_recommended_ram_gb=8.0,
        block_on_insufficient_hardware=False,
        tier="curated",
        provider="local",
        role="embedding" if model_class == ModelClass.OFFLINE_EMBEDDING else "rerank",
        created_at=None,
        activated_at=None,
        updated_at=None,
    )


def test_empty_model_ids_block_when_catalog_enabled() -> None:
    blocks = {
        "embedding_default": {"model_id": "", "source": "offline_catalog"},
        "rerank_default": {"model_id": "", "source": "offline_catalog"},
    }
    with patch("local_rag.db.model_catalog_store.is_model_catalog_enabled", return_value=True):
        issues = validate_platform_model_readiness(blocks)
    assert any(i.code == "MODEL_NOT_CONFIGURED" for i in issues)


def test_downloading_model_blocks_save() -> None:
    embed = _row(repo_id="BAAI/bge-base-en-v1.5", model_class=ModelClass.OFFLINE_EMBEDDING, status=ModelStatus.DOWNLOADING, download_pct=40)
    rerank = replace(_row(repo_id="BAAI/bge-reranker-base", model_class=ModelClass.OFFLINE_RERANKING), role="rerank")
    blocks = {
        "embedding_default": {"model_id": embed.repo_id, "source": "offline_catalog"},
        "rerank_default": {"model_id": rerank.repo_id, "source": "offline_catalog"},
    }

    def fake_row(repo_id: str, active_only: bool = False):
        if repo_id == embed.repo_id:
            return embed
        if repo_id == rerank.repo_id:
            return rerank
        return None

    with (
        patch("local_rag.db.model_catalog_store.is_model_catalog_enabled", return_value=True),
        patch("local_rag.db.model_catalog_store.get_catalog_row_by_repo_id", side_effect=fake_row),
    ):
        issues = validate_platform_model_readiness(blocks)
    assert any(i.code == "MODEL_NOT_ACTIVE" for i in issues)


def test_active_models_pass_when_server_ready() -> None:
    embed = _row(repo_id="BAAI/bge-base-en-v1.5", model_class=ModelClass.OFFLINE_EMBEDDING)
    rerank = replace(_row(repo_id="BAAI/bge-reranker-base", model_class=ModelClass.OFFLINE_RERANKING), role="rerank")
    blocks = {
        "embedding_default": {"model_id": embed.repo_id, "source": "offline_catalog"},
        "rerank_default": {"model_id": rerank.repo_id, "source": "offline_catalog"},
    }

    def fake_row(repo_id: str, active_only: bool = False):
        if repo_id == embed.repo_id:
            return embed
        if repo_id == rerank.repo_id:
            return rerank
        return None

    with (
        patch("local_rag.db.model_catalog_store.is_model_catalog_enabled", return_value=True),
        patch("local_rag.db.model_catalog_store.get_catalog_row_by_repo_id", side_effect=fake_row),
        patch(
            "local_rag.design.model_readiness.model_availability_on_server",
            return_value={"installed": True, "ready": True, "status": "local"},
        ),
    ):
        issues = validate_platform_model_readiness(blocks)
    assert not issues


def test_validate_platform_design_includes_readiness() -> None:
    from local_rag.design.validator import validate_platform_design

    design = PlatformDesign.from_dict(
        {
            "blocks": {
                "vector_store": {"provider": "chroma"},
                "structure": {"nodes": []},
                "embedding_default": {"model_id": "", "source": "offline_catalog"},
                "rerank_default": {"model_id": "", "source": "offline_catalog"},
            }
        }
    )
    with patch("local_rag.db.model_catalog_store.is_model_catalog_enabled", return_value=True):
        issues = validate_platform_design(design)
    assert any(i.code == "MODEL_NOT_CONFIGURED" for i in issues)
