"""Jenkins container alignment — bge monolith matches Jenkinsfile components."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from local_rag.models.routing import (
    MODEL_SERVER_REGISTRY,
    catalog_server_for_model,
    clear_routing_cache,
    list_known_server_ids,
    resolve_embedding_server_url,
    resolve_reranker_server_url,
    resolve_server_url,
)

ROOT = Path(__file__).resolve().parent.parent
APP_PATH = ROOT / "docker" / "model-server" / "app.py"
COMMON_PATH = ROOT / "docker" / "model-server" / "common.py"
PATHS_PATH = ROOT / "docker" / "model-server" / "catalog_paths.py"
CATALOG_PATH = ROOT / "docker" / "model-server" / "catalog_download.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def bge_app_module(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("SERVER_ID", "bge")
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-m3")
    monkeypatch.setenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3")
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(tmp_path / "local"))
    monkeypatch.setenv("MODEL_SERVER_PRELOAD", "false")
    monkeypatch.setenv("MODEL_SERVER_DOWNLOAD_ON_START", "false")
    _load_module("catalog_paths", PATHS_PATH)
    _load_module("catalog_download", CATALOG_PATH)
    _load_module("common", COMMON_PATH)
    return _load_module("model_server_app", APP_PATH)


def test_bge_embedding_resolves_bge_url(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_routing_cache()
    monkeypatch.setenv("MODEL_SERVER_EMBED_URL", "http://bge:8002")
    url = resolve_embedding_server_url("BAAI/bge-base-en-v1.5")
    assert url == "http://bge:8002"
    assert catalog_server_for_model("BAAI/bge-base-en-v1.5") == "embed-server"


def test_bge_rerank_resolves_bge_url(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_routing_cache()
    monkeypatch.setenv("MODEL_SERVER_RERANK_URL", "http://bge:8002")
    url = resolve_reranker_server_url("BAAI/bge-reranker-base")
    assert url == "http://bge:8002"
    assert catalog_server_for_model("BAAI/bge-reranker-base") == "rerank-server"


def test_model_server_registry_logical_ids_and_bge_default_urls() -> None:
    assert "bge" in MODEL_SERVER_REGISTRY
    assert "embed-server" in MODEL_SERVER_REGISTRY
    assert "rerank-server" in MODEL_SERVER_REGISTRY
    assert resolve_server_url("embed-server") == "http://bge:8002"
    assert resolve_server_url("rerank-server") == "http://bge:8002"


def test_compose_declares_bge_not_split_servers() -> None:
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "bge:" in text
    assert "embed-server:" not in text
    assert "rerank-server:" not in text
    assert "MODEL_SERVER_EMBED_URL: http://bge:8002" in text
    assert "MODEL_SERVER_RERANK_URL: http://bge:8002" in text
    assert "MODEL_SERVER_BGE_URL" not in text


def test_bge_service_lazy_load_uses_env_model_defaults() -> None:
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    bge_block = text.split("bge:", 1)[1].split("\n  api:", 1)[0]
    assert "MODEL_SERVER_BIND_HOST: \"0.0.0.0\"" in bge_block
    assert "MODEL_SERVER_PRELOAD: ${MODEL_SERVER_PRELOAD:-false}" in bge_block
    assert "EMBEDDING_MODEL: ${EMBEDDING_MODEL:-BAAI/bge-m3}" in bge_block
    assert "RERANKER_MODEL: ${RERANKER_MODEL:-BAAI/bge-reranker-v2-m3}" in bge_block
    assert "search_stacks.json" not in bge_block


def test_k8s_manifest_declares_bge_deployment() -> None:
    k8s = ROOT / "k8s"
    assert (k8s / "bge-deployment.yaml").is_file()
    assert not (k8s / "embed-server-deployment.yaml").is_file()
    assert not (k8s / "rerank-server-deployment.yaml").is_file()
    kustomize = (k8s / "kustomization.yaml").read_text(encoding="utf-8")
    assert "bge-deployment.yaml" in kustomize
    assert "embed-server-deployment.yaml" not in kustomize


def test_build_all_builds_bge() -> None:
    build_sh = (ROOT / "scripts" / "docker" / "build-all.sh").read_text(encoding="utf-8")
    build_ps1 = (ROOT / "scripts" / "docker" / "build-all.ps1").read_text(encoding="utf-8")
    assert "bge" in build_sh
    assert "embed-server" not in build_sh
    assert "rerank-server" not in build_sh
    assert "bge" in build_ps1
    assert "embed-server" not in build_ps1


def test_resolve_server_url_jina_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MODEL_SERVER_JINA_URL", raising=False)
    url = resolve_server_url("model-server-jina")
    assert url == "http://model-server-jina:8001"


def test_catalog_roles_map_to_distinct_logical_servers(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.compatibility.types import ModelSpec

    def _fake_spec(model_id: str):
        if model_id == "BAAI/bge-m3":
            return ModelSpec.from_dict({"id": model_id, "role": "embedding", "dimensions": 1024})
        if model_id == "BAAI/bge-reranker-base":
            return ModelSpec.from_dict({"id": model_id, "role": "rerank", "dimensions": 512})
        return None

    monkeypatch.setattr("local_rag.models.routing.get_model_spec", _fake_spec)
    assert catalog_server_for_model("BAAI/bge-m3") == "embed-server"
    assert catalog_server_for_model("BAAI/bge-reranker-base") == "rerank-server"


def test_bge_capabilities_exposes_embed_and_rerank_defaults(bge_app_module) -> None:
    client = TestClient(bge_app_module.app)
    response = client.get("/capabilities")
    assert response.status_code == 200
    data = response.json()
    assert data["server_id"] == "bge"
    assert isinstance(data["defaults"]["embedding"], str)
    assert data["defaults"]["embedding"]
    assert isinstance(data["defaults"]["rerank"], str)
    assert data["defaults"]["rerank"]


def test_bge_health_endpoint(bge_app_module) -> None:
    client = TestClient(bge_app_module.app)
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["server_id"] == "bge"
