"""Embedding server readiness gates for ingest."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from api.services.ingest_readiness import require_embedding_ready_for_ingest


def test_embedding_server_ready_when_no_http_server() -> None:
    with patch(
        "api.services.ingest_readiness.resolve_embedding_server_url",
        return_value="",
        autospec=True,
    ):
        with pytest.raises(HTTPException) as exc_info:
            require_embedding_ready_for_ingest()
        assert exc_info.value.status_code == 503


def test_require_embedding_ready_raises_503() -> None:
    with patch(
        "api.services.ingest_readiness.resolve_embedding_server_url",
        return_value="http://embed-server:8002",
        autospec=True,
    ), patch(
        "api.services.ingest_readiness.embedding_server_required_for_model",
        return_value=True,
        autospec=True,
    ), patch(
        "api.services.ingest_readiness.embedding_server_ready_for_ingest",
        return_value=False,
        autospec=True,
    ):
        with pytest.raises(HTTPException) as exc_info:
            require_embedding_ready_for_ingest()
        assert exc_info.value.status_code == 503


def test_embedding_server_ready_for_ingest_lazy_hf_capabilities() -> None:
    caps = {
        "policy": "lazy_hf",
        "defaults": {"embedding": "BAAI/bge-m3", "rerank": "BAAI/bge-reranker-v2-m3"},
    }
    with patch("local_rag.health._embedding_server_base_url", return_value="http://bge:8002", autospec=True), patch(
        "local_rag.models.routing.catalog_server_for_model",
        return_value="embed-server",
        autospec=True,
    ), patch(
        "local_rag.models.server_probe.fetch_server_capabilities",
        return_value=caps,
        autospec=True,
    ):
        from local_rag.health import embedding_server_ready_for_ingest

        assert embedding_server_ready_for_ingest(model_id="BAAI/bge-m3") is True


def test_embedding_server_not_ready_when_capabilities_unreachable() -> None:
    with patch("local_rag.health._embedding_server_base_url", return_value="http://bge:8002", autospec=True), patch(
        "local_rag.models.routing.catalog_server_for_model",
        return_value="embed-server",
        autospec=True,
    ), patch(
        "local_rag.models.server_probe.fetch_server_capabilities",
        return_value=None,
        autospec=True,
    ):
        from local_rag.health import embedding_server_ready_for_ingest

        assert embedding_server_ready_for_ingest(model_id="BAAI/bge-m3") is False


def test_embedding_server_not_ready_when_defaults_missing() -> None:
    caps = {"policy": "lazy_hf", "defaults": {"embedding": "", "rerank": ""}}
    with patch("local_rag.health._embedding_server_base_url", return_value="http://bge:8002", autospec=True), patch(
        "local_rag.models.routing.catalog_server_for_model",
        return_value="embed-server",
        autospec=True,
    ), patch(
        "local_rag.models.server_probe.fetch_server_capabilities",
        return_value=caps,
        autospec=True,
    ):
        from local_rag.health import embedding_server_ready_for_ingest

        assert embedding_server_ready_for_ingest(model_id="BAAI/bge-m3") is False


def test_embedding_server_falls_back_to_health_without_catalog_server() -> None:
    response = MagicMock(status_code=200)
    response.json.return_value = {"status": "ok", "ready": True}
    client = MagicMock()
    client.__enter__.return_value = client
    client.__exit__.return_value = None
    client.get.return_value = response
    with patch("local_rag.health._embedding_server_base_url", return_value="http://bge:8002", autospec=True), patch(
        "local_rag.models.routing.catalog_server_for_model",
        return_value="",
        autospec=True,
    ), patch(
        "httpx.Client",
        return_value=client,
    ):
        from local_rag.health import embedding_server_ready_for_ingest

        assert embedding_server_ready_for_ingest() is True


def test_embedding_server_not_ready_when_loading_via_health_fallback() -> None:
    response = MagicMock(status_code=200)
    response.json.return_value = {"status": "loading", "ready": False}
    client = MagicMock()
    client.__enter__.return_value = client
    client.__exit__.return_value = None
    client.get.return_value = response
    with patch("local_rag.health._embedding_server_base_url", return_value="http://bge:8002", autospec=True), patch(
        "local_rag.models.routing.catalog_server_for_model",
        return_value="",
        autospec=True,
    ), patch(
        "httpx.Client",
        return_value=client,
    ):
        from local_rag.health import embedding_server_ready_for_ingest

        assert embedding_server_ready_for_ingest() is False


def test_ingest_job_is_running_uses_redis_snapshot() -> None:
    from api.ingest_dispatch import ingest_job_is_running

    fallback = {"running": True, "status": "queued"}
    lock = __import__("threading").Lock()
    with patch("api.ingest_dispatch.queue_enabled", return_value=True, autospec=True), patch(
        "api.ingest_dispatch.os.getenv",
        side_effect=lambda key, default="": "redis://localhost" if key == "REDIS_URL" else default,
        autospec=True,
    ), patch("api.ingest_dispatch.ingest_job_repository") as repo:
        repo.get_namespace_job.return_value = MagicMock(
            to_dict=lambda: {"running": False, "status": "error"},
        )
        assert ingest_job_is_running("proposals", fallback, lock) is False
