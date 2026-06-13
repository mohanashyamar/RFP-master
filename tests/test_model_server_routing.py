"""Model-server URL resolution from catalog metadata and environment."""

from __future__ import annotations

import json

import pytest

from local_rag.models.routing import (
    MODEL_SERVER_REGISTRY,
    catalog_server_for_model,
    list_known_server_ids,
    resolve_embedding_server_url,
    resolve_server_url,
    validate_embedding_route_for_ingest,
)


def test_bge_base_resolves_embed_server_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EMBEDDING_SERVER_URL", raising=False)
    monkeypatch.setenv("MODEL_SERVER_EMBED_URL", "http://embed-server:8002")
    url = resolve_embedding_server_url("BAAI/bge-base-en-v1.5")
    assert url == "http://embed-server:8002"
    assert catalog_server_for_model("BAAI/bge-base-en-v1.5") == "embed-server"


def test_bge_small_resolves_via_catalog_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EMBEDDING_SERVER_URL", raising=False)
    monkeypatch.setenv("MODEL_SERVER_EMBED_URL", "http://embed-server:8002")
    url = resolve_embedding_server_url("BAAI/bge-small-en-v1.5")
    assert url == "http://embed-server:8002"


def test_resolve_server_url_compose_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MODEL_SERVER_JINA_URL", raising=False)
    url = resolve_server_url("model-server-jina")
    assert url == "http://model-server-jina:8001"


def test_validate_embedding_route_missing_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EMBEDDING_SERVER_URL", raising=False)
    monkeypatch.delenv("MODEL_SERVER_EMBED_URL", raising=False)
    msg = validate_embedding_route_for_ingest("vendor/unknown-embedding")
    assert msg is not None
    assert "vendor/unknown-embedding" in msg


def test_model_server_registry_covers_logical_ids() -> None:
    assert "bge" in MODEL_SERVER_REGISTRY
    assert "embed-server" in MODEL_SERVER_REGISTRY
    assert "rerank-server" in MODEL_SERVER_REGISTRY
    assert set(list_known_server_ids()) == set(MODEL_SERVER_REGISTRY.keys())


def test_resolve_model_endpoint_from_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.compatibility.types import ModelSpec
    from local_rag.models.routing import clear_routing_cache, resolve_model_endpoint

    def _fake_spec(model_id: str):
        endpoints = {
            "BAAI/bge-m3": "/embed",
            "BAAI/bge-reranker-v2-m3": "/rerank",
        }
        endpoint = endpoints.get(model_id)
        if endpoint is None:
            return None
        return ModelSpec.from_dict({"id": model_id, "role": "embedding", "endpoint": endpoint})

    monkeypatch.setattr("local_rag.models.routing.get_model_spec", _fake_spec)
    clear_routing_cache()
    monkeypatch.delenv("EMBEDDING_SERVER_ENDPOINT", raising=False)
    assert resolve_model_endpoint("BAAI/bge-m3", role="embedding", default="/embed") == "/embed"
    assert resolve_model_endpoint("BAAI/bge-reranker-v2-m3", role="rerank", default="/rerank") == "/rerank"
