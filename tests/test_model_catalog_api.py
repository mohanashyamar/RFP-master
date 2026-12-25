"""API tests for global model catalog routes."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.db.model_catalog_types import (
    ModelCatalogRow,
    ModelClass,
    ModelStatus,
)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _sample_row() -> ModelCatalogRow:
    return ModelCatalogRow(
        id="11111111-1111-1111-1111-111111111111",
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
        rerank_passage_tokens=1024,
        min_recommended_ram_gb=16.0,
        block_on_insufficient_hardware=False,
        tier="curated",
        provider="local",
        role="embedding",
        created_at=None,
        activated_at=None,
        updated_at=None,
    )


def test_active_models_requires_postgres(client: TestClient) -> None:
    with patch("api.routes.model_catalog.is_model_catalog_enabled", return_value=False, autospec=True):
        response = client.get("/api/models/active")
    assert response.status_code == 503


def test_active_models_customer_payload(client: TestClient) -> None:
    row = _sample_row()
    with patch("api.routes.model_catalog.is_model_catalog_enabled", return_value=True, autospec=True):
        with patch(
            "api.services.model_catalog_service.list_customer_active_models",
            return_value=[{
                "id": row.id,
                "repo_id": row.repo_id,
                "display_name": row.display_name,
                "model_class": row.model_class.value,
                "embedding_dim": row.embedding_dim,
            }],
            autospec=True,
        ):
            response = client.get("/api/models/active?class=offline_embedding")
    assert response.status_code == 200
    body = response.json()
    assert body["models"][0]["repo_id"] == "BAAI/bge-m3"
    assert "local_dir" not in body["models"][0]


def test_admin_provision_requires_platform_admin(client: TestClient) -> None:
    response = client.post(
        "/api/admin/models/provision",
        json={
            "repo_id": "BAAI/bge-m3",
            "model_class": "offline_embedding",
        },
    )
    assert response.status_code in {401, 403}


def test_admin_search_hub_requires_platform_admin(client: TestClient) -> None:
    response = client.get("/api/admin/models/search-hub?query=bge")
    assert response.status_code in {401, 403}


def test_admin_search_hub_with_admin_scope(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_API_KEYS", '{"admin-key":["*"]}')
    with patch("api.routes.model_catalog.is_model_catalog_enabled", return_value=True, autospec=True):
        with patch(
            "api.services.model_catalog_service.search_huggingface_hub",
            new_callable=AsyncMock,
            return_value=[{"repo_id": "BAAI/bge-m3", "already_registered": False}],
        ):
            response = client.get(
                "/api/admin/models/search-hub?query=bge",
                headers={"X-API-Key": "admin-key"},
            )
    assert response.status_code == 200
    assert response.json()["models"][0]["repo_id"] == "BAAI/bge-m3"


def test_should_start_catalog_download_offline_embedding() -> None:
    from api.services.model_catalog_service import should_start_catalog_download

    row = _sample_row()
    pending = ModelCatalogRow(**{**row.__dict__, "status": ModelStatus.PENDING})
    assert should_start_catalog_download(pending, start_download=True) is True
    assert should_start_catalog_download(pending, start_download=False) is False


def test_should_start_catalog_download_skips_online_llm() -> None:
    from api.services.model_catalog_service import should_start_catalog_download

    row = _sample_row()
    online = ModelCatalogRow(
        **{
            **row.__dict__,
            "model_class": ModelClass.ONLINE_LLM,
            "local_dir": None,
            "status": ModelStatus.ACTIVE,
        },
    )
    assert should_start_catalog_download(online, start_download=True) is False


def test_admin_provision_enqueues_download(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    row = _sample_row()
    pending_row = ModelCatalogRow(
        **{**row.__dict__, "status": ModelStatus.PENDING, "download_pct": 0},
    )
    monkeypatch.setenv("SMARTD_API_KEYS", '{"admin-key":["*"]}')
    with patch("api.routes.model_catalog.is_model_catalog_enabled", return_value=True, autospec=True):
        with patch(
            "api.services.model_catalog_service.provision_catalog_model",
            return_value=pending_row,
            autospec=True,
        ):
            with patch(
                "api.services.model_catalog_service.should_start_catalog_download",
                return_value=True,
                autospec=True,
            ):
                with patch("api.routes.model_catalog.enqueue_model_download", autospec=True) as enqueue_mock:
                    with patch("api.routes.model_catalog.is_download_running", return_value=True, autospec=True):
                        response = client.post(
                            "/api/admin/models/provision",
                            json={
                                "repo_id": "BAAI/bge-m3",
                                "model_class": "offline_embedding",
                                "start_download": True,
                            },
                            headers={"X-API-Key": "admin-key"},
                        )
    assert response.status_code == 202
    enqueue_mock.assert_called_once_with(pending_row.id)
    assert response.json()["download_enqueued"] is True


def test_admin_delete_model_success(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    model_id = "11111111-1111-1111-1111-111111111111"
    monkeypatch.setenv("SMARTD_API_KEYS", '{"admin-key":["*"]}')
    with patch("api.routes.model_catalog.is_model_catalog_enabled", return_value=True, autospec=True):
        with patch(
            "api.services.model_catalog_service.remove_model",
            return_value={"deleted": True, "id": model_id},
            autospec=True,
        ):
            response = client.delete(
                f"/api/admin/models/{model_id}",
                headers={"X-API-Key": "admin-key"},
            )
    assert response.status_code == 200
