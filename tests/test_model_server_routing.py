"""Model-server URL resolution from catalog + servers registry."""

from __future__ import annotations

import json

import pytest

from local_rag.models.routing import (
    catalog_server_for_model,
    resolve_embedding_server_url,
    resolve_server_url,
    validate_embedding_route_for_ingest,
)
from local_rag.models.servers import load_servers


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


def test_resolve_server_url_from_registry_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MODEL_SERVER_JINA_URL", raising=False)
    url = resolve_server_url("model-server-jina")
    assert url == "http://model-server-jina:8001"


def test_validate_embedding_route_missing_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EMBEDDING_SERVER_URL", raising=False)
    monkeypatch.delenv("MODEL_SERVER_EMBED_URL", raising=False)
    msg = validate_embedding_route_for_ingest("vendor/unknown-embedding")
    assert msg is not None
    assert "vendor/unknown-embedding" in msg


def test_all_catalog_inference_models_have_server() -> None:
    from pathlib import Path

    catalog_path = Path(__file__).resolve().parent.parent / "models" / "catalog.json"
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    registry = load_servers()
    for row in data.get("models", []):
        if row.get("role") not in ("embedding", "rerank"):
            continue
        server = str(row.get("server", "") or "").strip()
        assert server, f"catalog model {row.get('id')} missing server"
        assert server in registry, f"unknown server {server!r} for {row.get('id')}"


def test_resolve_model_endpoint_from_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.models.routing import clear_routing_cache, resolve_model_endpoint

    clear_routing_cache()
    monkeypatch.delenv("EMBEDDING_SERVER_ENDPOINT", raising=False)
    assert resolve_model_endpoint("BAAI/bge-m3", role="embedding", default="/embed") == "/embed"
    assert resolve_model_endpoint("BAAI/bge-reranker-v2-m3", role="rerank", default="/rerank") == "/rerank"
