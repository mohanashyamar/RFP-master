"""Org-scoped LLM catalog resolution for generation."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from local_rag.db.model_catalog_types import ModelCatalogRow, ModelClass, ModelStatus
from local_rag.generation.config import GenerationConfig
from local_rag.generation.runtime import generation_llm_env
from local_rag.llm import _resolve_llm_connection


def _platform_llm_row() -> ModelCatalogRow:
    return ModelCatalogRow(
        id="platform-llm",
        org_id=None,
        repo_id="gpt-4o",
        display_name="GPT-4o",
        model_class=ModelClass.ONLINE_LLM,
        status=ModelStatus.ACTIVE,
        download_pct=100,
        error_message=None,
        local_dir=None,
        base_url="https://api.openai.com/v1",
        api_key_enc=None,
        provider_tag="openai",
        embedding_dim=None,
        max_tokens=None,
        query_style=None,
        embedding_family=None,
        tags=(),
        hf_downloads=None,
        hf_likes=None,
        cloud_inference_provider=None,
        cloud_model_id=None,
        compatible_rerankers=(),
        endpoint=None,
        recommended_chunk_tokens=None,
        recommended_overlap_tokens=None,
        rerank_passage_tokens=None,
        min_recommended_ram_gb=None,
        block_on_insufficient_hardware=False,
        tier="curated",
        provider="openai",
        role="chat",
        created_at=None,
        activated_at=None,
        updated_at=None,
    )


def _org_llm_row() -> ModelCatalogRow:
    platform = _platform_llm_row()
    return ModelCatalogRow(
        **{
            **platform.__dict__,
            "id": "org-llm",
            "org_id": "acme",
            "api_key_enc": "enc",
        },
    )


def test_resolve_llm_catalog_row_prefers_org_row() -> None:
    from local_rag.db.model_catalog_resolve import resolve_llm_catalog_row

    org_row = _org_llm_row()
    with patch(
        "local_rag.db.model_catalog_resolve.get_catalog_row_by_repo_id",
        return_value=org_row,
    ) as lookup_mock:
        row = resolve_llm_catalog_row("gpt-4o", org_id="acme")
    assert row is org_row
    lookup_mock.assert_called()


def test_generation_uses_org_catalog_api_key() -> None:
    org_row = _org_llm_row()
    cfg = GenerationConfig(enabled=True, provider="openai", model="gpt-4o")
    with patch(
        "local_rag.db.model_catalog_resolve.resolve_llm_catalog_row",
        return_value=org_row,
    ):
        with patch(
            "local_rag.db.model_catalog_store.decrypt_catalog_api_key",
            return_value="sk-org-key",
        ):
            with generation_llm_env(cfg, org_id="acme"):
                provider, api_key, model, base_url = _resolve_llm_connection()
    assert provider == "openai"
    assert api_key == "sk-org-key"
    assert model == "gpt-4o"
    assert base_url == "https://api.openai.com/v1"


def test_generation_prefers_org_catalog_key_over_global_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org_row = _org_llm_row()
    cfg = GenerationConfig(enabled=True, provider="openai", model="gpt-4o")
    monkeypatch.setenv("LLM_API_KEY", "sk-global-key")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    with patch(
        "local_rag.db.model_catalog_resolve.resolve_llm_catalog_row",
        return_value=org_row,
    ):
        with patch(
            "local_rag.db.model_catalog_store.decrypt_catalog_api_key",
            return_value="sk-org-key",
        ):
            with generation_llm_env(cfg, org_id="acme"):
                provider, api_key, model, base_url = _resolve_llm_connection()
    assert provider == "openai"
    assert api_key == "sk-org-key"
    assert model == "gpt-4o"
