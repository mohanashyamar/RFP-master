"""Catalog download path validation on the model-server."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "docker" / "model-server" / "catalog_download.py"
PATHS_MODULE = ROOT / "docker" / "model-server" / "catalog_paths.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def catalog_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    models_root = tmp_path / "models"
    models_root.mkdir()
    monkeypatch.setenv("MODELS_ROOT", str(models_root))
    monkeypatch.delenv("LOCAL_MODELS_DIR", raising=False)
    return _load_module("catalog_paths", PATHS_MODULE), models_root


@pytest.fixture
def catalog_download(catalog_paths):
    paths_module, models_root = catalog_paths
    sys.modules["catalog_paths"] = paths_module
    module = _load_module("catalog_download", CATALOG_PATH)
    return module, models_root


def test_remove_catalog_model_dir_allows_under_models_root(catalog_download) -> None:
    module, models_root = catalog_download
    target = models_root / "embedding" / "BAAI-bge-m3"
    target.mkdir(parents=True)
    (target / "config.json").write_text("{}", encoding="utf-8")
    module.remove_catalog_model_dir(target)
    assert not target.exists()


def test_catalog_storage_path_builds_under_models_root(catalog_paths) -> None:
    module, models_root = catalog_paths
    path = module.catalog_storage_path("BAAI/bge-m3", "offline_embedding")
    assert path == models_root / "embedding" / "BAAI__bge-m3"


def test_resolve_catalog_dir_rebuilds_path_under_models_root(catalog_paths) -> None:
    module, models_root = catalog_paths
    requested = models_root / "embedding" / "BAAI__bge-m3"
    assert module.resolve_catalog_dir(str(requested)) == requested


def test_resolve_catalog_dir_rejects_path_outside_models_root(catalog_paths, tmp_path: Path) -> None:
    module, _models_root = catalog_paths
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(ValueError, match="outside allowed model storage"):
        module.resolve_catalog_dir(str(outside))


def test_resolve_catalog_dir_rejects_traversal(catalog_paths, tmp_path: Path) -> None:
    module, models_root = catalog_paths
    outside = tmp_path / "escape"
    outside.mkdir()
    traversal = str(models_root / "embedding" / ".." / ".." / "escape")
    with pytest.raises(ValueError, match="outside allowed model storage"):
        module.resolve_catalog_dir(traversal)
