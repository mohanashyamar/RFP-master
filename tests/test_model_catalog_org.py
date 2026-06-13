"""Org-scoped model catalog credential resolution."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.db.model_catalog_types import ModelCatalogRow, ModelClass, ModelStatus
from local_rag.providers.inference_backend import jina_api_key


def _platform_jina_row() -> ModelCatalogRow:
    return ModelCatalogRow(
        id="platform-id",
        org_id=None,
        repo_id="jinaai/jina-embeddings-v3",
        display_name="Jina v3",
        model_class=ModelClass.OFFLINE_EMBEDDING,
        status=ModelStatus.ACTIVE,
        download_pct=100,
        error_message=None,
        local_dir=None,
        base_url=None,
        api_key_enc=None,
        provider_tag=None,
        embedding_dim=1024,
        max_tokens=8192,
        query_style="plain",
        embedding_family="jina",
        tags=(),
        hf_downloads=None,
        hf_likes=None,
        cloud_inference_provider="jina_cloud",
        cloud_model_id="jina-embeddings-v3",
        compatible_rerankers=(),
        endpoint=None,
        recommended_chunk_tokens=None,
        recommended_overlap_tokens=None,
        rerank_passage_tokens=None,
        min_recommended_ram_gb=None,
        block_on_insufficient_hardware=False,
        tier="curated",
        provider="jina",
        role="embedding",
        created_at=None,
        activated_at=None,
        updated_at=None,
    )


def _org_jina_row() -> ModelCatalogRow:
    platform = _platform_jina_row()
    return ModelCatalogRow(
        **{
            **platform.__dict__,
            "id": "org-row-id",
            "org_id": "acme",
            "api_key_enc": "enc-key",
        },
    )


def test_jina_api_key_prefers_org_catalog_row() -> None:
    org_row = _org_jina_row()
    with patch("local_rag.org.context.get_active_org_id", return_value="acme"):
        with patch(
            "local_rag.db.model_catalog_store.get_catalog_row_by_repo_id",
            return_value=org_row,
        ):
            with patch(
                "local_rag.db.model_catalog_store.decrypt_catalog_api_key",
                return_value="org-jina-key",
            ):
                assert jina_api_key(catalog_model_id="jinaai/jina-embeddings-v3") == "org-jina-key"


def test_org_has_cloud_credential_true_when_key_present() -> None:
    from local_rag.db.model_catalog_org import org_has_cloud_credential

    org_row = _org_jina_row()
    with patch(
        "local_rag.db.model_catalog_org.get_org_catalog_row_by_repo_id",
        return_value=org_row,
    ):
        assert org_has_cloud_credential(
            "acme",
            repo_id="jinaai/jina-embeddings-v3",
            model_class=ModelClass.OFFLINE_EMBEDDING,
        )


def test_customer_payload_marks_cloud_models() -> None:
    from api.services.model_catalog_service import customer_row_payload

    row = _platform_jina_row()
    with patch(
        "api.services.model_catalog_service.org_has_cloud_credential",
        return_value=True,
    ):
        payload = customer_row_payload(row, org_id="acme")
    assert payload["requires_org_credential"] is True
    assert payload["org_connected"] is True
