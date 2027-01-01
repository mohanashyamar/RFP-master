"""Fetch helpers fail closed when downloads are not opted in."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.bench.fetch import fetch_models, fetch_scifact, require_local_models


def test_fetch_scifact_offline_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="SciFact is not cached"):
        fetch_scifact(cache_dir=tmp_path, offline=True)


def test_require_local_models_fails_without_weights(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MODELS_ROOT", str(tmp_path))
    monkeypatch.setenv("ALLOW_MODEL_AUTO_DOWNLOAD", "false")
    monkeypatch.setattr("local_rag.bench.fetch.is_model_cached_locally", lambda _model_id: False)
    with pytest.raises(RuntimeError, match="automatic model downloads are disabled"):
        require_local_models(need_reranker=True)


def test_fetch_models_without_opt_in_does_not_download(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MODELS_ROOT", str(tmp_path))
    monkeypatch.setenv("ALLOW_MODEL_AUTO_DOWNLOAD", "false")
    monkeypatch.setattr("local_rag.bench.fetch.is_model_cached_locally", lambda _model_id: False)
    with pytest.raises(RuntimeError, match="fetch-models --allow-download"):
        fetch_models(allow_download=False)
