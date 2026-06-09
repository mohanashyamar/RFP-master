"""Embed/rerank server split — registry and manifest alignment."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from local_rag.models.routing import (
    catalog_server_for_model,
    clear_routing_cache,
    resolve_embedding_server_url,
    resolve_reranker_server_url,
    resolve_server_url,
)
from local_rag.models.servers import load_servers


def test_bge_embedding_resolves_embed_server_url(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_routing_cache()
    monkeypatch.delenv("EMBEDDING_SERVER_URL", raising=False)
    monkeypatch.setenv("MODEL_SERVER_EMBED_URL", "http://embed-server:8002")
    url = resolve_embedding_server_url("BAAI/bge-base-en-v1.5")
    assert url == "http://embed-server:8002"
    assert catalog_server_for_model("BAAI/bge-base-en-v1.5") == "embed-server"


def test_bge_rerank_resolves_rerank_server_url(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_routing_cache()
    monkeypatch.delenv("RERANKER_SERVER_URL", raising=False)
    monkeypatch.setenv("MODEL_SERVER_RERANK_URL", "http://rerank-server:8003")
    url = resolve_reranker_server_url("BAAI/bge-reranker-base")
    assert url == "http://rerank-server:8003"
    assert catalog_server_for_model("BAAI/bge-reranker-base") == "rerank-server"


def test_servers_registry_has_split_entries() -> None:
    registry = load_servers()
    assert "embed-server" in registry
    assert "rerank-server" in registry
    assert registry["embed-server"]["url_env"] == "MODEL_SERVER_EMBED_URL"
    assert registry["rerank-server"]["url_env"] == "MODEL_SERVER_RERANK_URL"


def test_compose_declares_embed_and_rerank_services() -> None:
    text = (Path(__file__).resolve().parents[1] / "docker-compose.yml").read_text(encoding="utf-8")
    assert "embed-server:" in text
    assert "rerank-server:" in text
    assert "MODEL_SERVER_EMBED_URL:" in text
    assert "MODEL_SERVER_RERANK_URL:" in text
    assert "MODEL_SERVER_BGE_URL" not in text


def test_k8s_manifests_declare_split_deployments() -> None:
    k8s = Path(__file__).resolve().parents[1] / "k8s"
    assert (k8s / "embed-server-deployment.yaml").is_file()
    assert (k8s / "rerank-server-deployment.yaml").is_file()
    assert not (k8s / "model-server-deployment.yaml").is_file()
    kustomize = (k8s / "kustomization.yaml").read_text(encoding="utf-8")
    assert "embed-server-deployment.yaml" in kustomize
    assert "rerank-server-deployment.yaml" in kustomize


def test_resolve_server_url_jina_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MODEL_SERVER_JINA_URL", raising=False)
    url = resolve_server_url("model-server-jina")
    assert url == "http://model-server-jina:8001"


def test_catalog_roles_map_to_distinct_servers() -> None:
    catalog_path = Path(__file__).resolve().parents[1] / "models" / "catalog.json"
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    bge_embed = next(m for m in data["models"] if m["id"] == "BAAI/bge-m3")
    bge_rerank = next(m for m in data["models"] if m["id"] == "BAAI/bge-reranker-base")
    assert bge_embed["server"] == "embed-server"
    assert bge_rerank["server"] == "rerank-server"
