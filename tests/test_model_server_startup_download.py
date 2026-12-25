"""Fresh model-server startup downloads missing embedding weights."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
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
def catalog_download(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("MODELS_ROOT", str(tmp_path / "models"))
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(tmp_path / "local"))
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-m3")
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    # Downloads now require an explicit opt-in (ALLOW_MODEL_AUTO_DOWNLOAD, default false).
    monkeypatch.setenv("ALLOW_MODEL_AUTO_DOWNLOAD", "true")
    _load_module("catalog_paths", PATHS_PATH)
    _load_module("common", COMMON_PATH)
    return _load_module("catalog_download", CATALOG_PATH)


def test_startup_models_include_demo_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-m3")
    common = _load_module("common", COMMON_PATH)
    assert common.startup_embedding_models()[0] == "BAAI/bge-small-en-v1.5"
    assert "BAAI/bge-m3" in common.startup_embedding_models()


def test_ensure_local_weights_downloads_missing_demo_model(
    catalog_download,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    downloaded: list[str] = []

    def fake_download(job) -> None:
        downloaded.append(job.repo_id)
        target = Path(job.local_dir)
        target.mkdir(parents=True, exist_ok=True)
        (target / "config.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(catalog_download, "_run_snapshot_download", fake_download)
    missing = str(tmp_path / "absent" / "embedding" / "BAAI__bge-small-en-v1.5")
    path = catalog_download.ensure_local_weights(missing, "embedding")
    assert downloaded == ["BAAI/bge-small-en-v1.5"]
    assert Path(path).is_dir()
    assert (Path(path) / "config.json").is_file()
    assert Path(path) == tmp_path / "models" / "embedding" / "BAAI__bge-small-en-v1.5"


def test_ensure_local_weights_skips_download_when_local_dir_exists(
    catalog_download,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    weights = tmp_path / "local" / "BAAI__bge-small-en-v1.5"
    weights.mkdir(parents=True)
    (weights / "config.json").write_text("{}", encoding="utf-8")

    def fail_download(job) -> None:
        raise AssertionError(f"unexpected download for {job.repo_id}")

    monkeypatch.setattr(catalog_download, "_run_snapshot_download", fail_download)
    path = catalog_download.ensure_local_weights("BAAI/bge-small-en-v1.5", "embedding")
    assert path == str(weights)


def test_ensure_local_weights_refuses_offline_download(
    catalog_download,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "true")
    with pytest.raises(RuntimeError, match="Hub download is offline"):
        catalog_download.ensure_local_weights("BAAI/bge-small-en-v1.5", "embedding")
