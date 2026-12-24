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
def model_server_module(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("SERVER_ID", "bge")
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-m3")
    monkeypatch.setenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3")
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(tmp_path / "local"))
    monkeypatch.setenv("MODEL_SERVER_PRELOAD", "false")
    monkeypatch.setenv("MODEL_SERVER_DOWNLOAD_ON_START", "false")
    _load_module("catalog_paths", PATHS_PATH)
    _load_module("catalog_download", CATALOG_PATH)
    common = _load_module("common", COMMON_PATH)
    module = _load_module("model_server_app", APP_PATH)
    return module, common


def test_default_embed_and_rerank_ids_are_strings(model_server_module) -> None:
    _, common = model_server_module
    embed_id = common.default_embed_id()
    rerank_id = common.default_rerank_id()
    assert isinstance(embed_id, str)
    assert isinstance(rerank_id, str)
    assert embed_id == "BAAI/bge-m3"
    assert rerank_id == "BAAI/bge-reranker-v2-m3"


def test_capabilities_returns_json_serializable_defaults(model_server_module) -> None:
    module, _ = model_server_module
    payload = module.capabilities()
    json.dumps(payload)
    assert isinstance(payload["defaults"]["embedding"], str)
    assert isinstance(payload["defaults"]["rerank"], str)
    assert payload["policy"] == "lazy_hf"


def test_capabilities_endpoint_via_test_client(model_server_module) -> None:
    module, _ = model_server_module
    client = TestClient(module.app)
    response = client.get("/capabilities")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["defaults"]["embedding"], str)
    assert data["defaults"]["embedding"] == "BAAI/bge-m3"


def test_scan_local_model_ids_returns_hub_ids(model_server_module, tmp_path: Path) -> None:
    _, common = model_server_module
    local_root = tmp_path / "local"
    local_root.mkdir(parents=True, exist_ok=True)
    (local_root / "BAAI-bge-m3").mkdir()
    import os

    os.environ["LOCAL_MODELS_DIR"] = str(local_root)
    ids = common.scan_local_model_ids()
    assert ids == ["BAAI/bge-m3"]
