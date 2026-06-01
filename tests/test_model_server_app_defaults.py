"""Model-server app defaults and /capabilities contract."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
APP_PATH = ROOT / "docker" / "model-server" / "app.py"


def _load_model_server_app():
    spec = importlib.util.spec_from_file_location("model_server_app", APP_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["model_server_app"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def model_server_module(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    stacks = ROOT / "models" / "search_stacks.json"
    servers = ROOT / "models" / "servers.json"
    monkeypatch.setenv("SERVER_ID", "model-server-bge")
    monkeypatch.setenv("SEARCH_STACKS_PATH", str(stacks))
    monkeypatch.setenv("SERVERS_JSON_PATH", str(servers))
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(tmp_path / "local"))
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("RERANKER_MODEL", raising=False)
    module = _load_model_server_app()
    module._default_embed_id_cache = ""
    module._default_rerank_id_cache = ""
    return module


def test_default_embed_and_rerank_ids_are_strings(model_server_module) -> None:
    embed_id = model_server_module._default_embed_id()
    rerank_id = model_server_module._default_rerank_id()
    assert isinstance(embed_id, str)
    assert isinstance(rerank_id, str)
    assert embed_id == "BAAI/bge-m3"
    assert rerank_id == "BAAI/bge-reranker-v2-m3"


def test_capabilities_returns_json_serializable_defaults(model_server_module) -> None:
    payload = model_server_module.capabilities()
    json.dumps(payload)
    assert isinstance(payload["defaults"]["embedding"], str)
    assert isinstance(payload["defaults"]["rerank"], str)
    assert payload["policy"] == "lazy_hf"


def test_capabilities_endpoint_via_test_client(model_server_module) -> None:
    client = TestClient(model_server_module.app)
    response = client.get("/capabilities")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["defaults"]["embedding"], str)
    assert data["defaults"]["embedding"] == "BAAI/bge-m3"


def test_scan_local_model_ids_returns_hub_ids(model_server_module, tmp_path: Path) -> None:
    local_root = tmp_path / "local"
    local_root.mkdir(parents=True, exist_ok=True)
    (local_root / "BAAI-bge-m3").mkdir()
    import os

    os.environ["LOCAL_MODELS_DIR"] = str(local_root)
    ids = model_server_module._scan_local_model_ids()
    assert ids == ["BAAI/bge-m3"]
