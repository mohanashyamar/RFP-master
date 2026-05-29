"""Registry path selection when models/local is read-only (Docker Desktop + Windows)."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.models import local_registry
from local_rag.models.paths import local_models_registry_root, local_models_root


def test_registry_root_falls_back_when_weights_mount_read_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    weights = tmp_path / "models" / "local"
    weights.mkdir(parents=True)
    monkeypatch.setattr("local_rag.models.paths.config.PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("LOCAL_MODELS_REGISTRY_DIR", raising=False)

    def _not_writable() -> bool:
        return False

    monkeypatch.setattr("local_rag.models.paths._models_weights_root_writable", _not_writable)
    reg_root = local_models_registry_root()
    assert reg_root == (tmp_path / ".cache" / "model-registry").resolve()
    assert reg_root != local_models_root().resolve()


def test_save_registry_uses_fallback_on_read_only_weights(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    weights = tmp_path / "models" / "local"
    weights.mkdir(parents=True)
    model_dir = weights / "demo-model"
    model_dir.mkdir()
    monkeypatch.setattr("local_rag.models.paths.config.PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("LOCAL_MODELS_REGISTRY_DIR", raising=False)
    monkeypatch.setattr("local_rag.models.paths._models_weights_root_writable", lambda: False)
    monkeypatch.setattr(
        local_registry,
        "model_local_dir",
        lambda _mid: model_dir,
    )
    monkeypatch.setattr(local_registry, "is_installed", lambda _mid: True)

    local_registry.register_model("demo/model", model_dir)

    reg_file = tmp_path / ".cache" / "model-registry" / "registry.json"
    assert reg_file.is_file()
    assert not (weights / "registry.json").exists()
