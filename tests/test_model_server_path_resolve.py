"""Catalog path fallback when the model-server directory is missing."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
COMMON_PATH = ROOT / "docker" / "model-server" / "common.py"


def _load_common():
    spec = importlib.util.spec_from_file_location("model_server_common_paths", COMMON_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_hub_id_from_catalog_dir_uses_double_underscore() -> None:
    common = _load_common()
    assert common.hub_id_from_local_dir("BAAI__bge-small-en-v1.5") == "BAAI/bge-small-en-v1.5"
    assert common.hub_id_from_local_dir("BAAI-bge-m3") == "BAAI/bge-m3"


def test_missing_catalog_path_falls_back_to_hub_id(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    common = _load_common()
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(tmp_path / "missing-local"))
    monkeypatch.setenv("MODELS_ROOT", str(tmp_path / "missing-models"))
    missing = str(tmp_path / "models" / "embedding" / "BAAI__bge-small-en-v1.5")
    assert common.resolve_local_model_ref(missing) == "BAAI/bge-small-en-v1.5"


def test_missing_catalog_path_uses_local_weights(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    common = _load_common()
    local_root = tmp_path / "local"
    weights = local_root / "BAAI__bge-small-en-v1.5"
    weights.mkdir(parents=True)
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(local_root))
    monkeypatch.setenv("MODELS_ROOT", str(tmp_path / "models"))
    missing = str(tmp_path / "models" / "embedding" / "BAAI__bge-small-en-v1.5")
    assert common.resolve_local_model_ref(missing) == str(weights)


def test_hub_id_resolves_catalog_models_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    common = _load_common()
    models_root = tmp_path / "models"
    weights = models_root / "embedding" / "BAAI__bge-small-en-v1.5"
    weights.mkdir(parents=True)
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(tmp_path / "local"))
    monkeypatch.setenv("MODELS_ROOT", str(models_root))
    assert common.resolve_local_model_ref("BAAI/bge-small-en-v1.5") == str(weights)
