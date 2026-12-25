"""App-level catalog delete path guard tests."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP_PATH = ROOT / "docker" / "model-server" / "app.py"
COMMON_PATH = ROOT / "docker" / "model-server" / "common.py"
PATHS_PATH = ROOT / "docker" / "model-server" / "catalog_paths.py"
CATALOG_PATH = ROOT / "docker" / "model-server" / "catalog_download.py"


def _load_model_server_app(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    models_root = tmp_path / "models"
    models_root.mkdir()
    monkeypatch.setenv("SERVER_ID", "bge")
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-m3")
    monkeypatch.setenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3")
    monkeypatch.setenv("MODELS_ROOT", str(models_root))
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(tmp_path / "local"))
    monkeypatch.setenv("MODEL_SERVER_PRELOAD", "false")
    monkeypatch.setenv("MODEL_SERVER_DOWNLOAD_ON_START", "false")
    for name, path in (
        ("catalog_paths", PATHS_PATH),
        ("catalog_download", CATALOG_PATH),
        ("common", COMMON_PATH),
    ):
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    spec = importlib.util.spec_from_file_location("model_server_app", APP_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["model_server_app"] = module
    spec.loader.exec_module(module)
    return module, models_root


def test_catalog_delete_rejects_unknown_model_class(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    module, _models_root = _load_model_server_app(monkeypatch, tmp_path)
    from fastapi.testclient import TestClient

    client = TestClient(module.app)
    response = client.request(
        "DELETE",
        "/catalog/files",
        json={"model_id": "BAAI/bge-m3", "model_class": "unknown"},
    )
    assert response.status_code == 400


def test_catalog_delete_removes_dir_under_models_root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    module, models_root = _load_model_server_app(monkeypatch, tmp_path)
    from fastapi.testclient import TestClient

    target = models_root / "embedding" / "BAAI__bge-m3"
    target.mkdir(parents=True)
    (target / "config.json").write_text("{}", encoding="utf-8")
    client = TestClient(module.app)
    response = client.request(
        "DELETE",
        "/catalog/files",
        json={"model_id": "BAAI/bge-m3", "model_class": "offline_embedding"},
    )
    assert response.status_code == 204
    assert not target.exists()
