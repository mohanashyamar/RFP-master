"""F8b kernel: scoped search, model registry, Anthropic LLM, Settings deprecation."""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.models.local_registry import register_model, uninstall_model
from local_rag.providers.llm.anthropic import AnthropicLLM
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.settings import get_settings
from local_rag.workspace.scoped_search import execute_scoped_search


def test_execute_scoped_search_org_unified_path() -> None:
    meta = RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False)
    ok_outcome = RetrievalOutcome(status="ok", message="ok", results=[], metadata=meta)
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "p1", "index": {}}
    with (
        patch("local_rag.workspace.scoped_search.require_org_id", return_value="org-a"),
        patch("local_rag.workspace.scoped_search.filter_project_ids_for_org", return_value=["p1"]),
        patch("local_rag.workspace.scoped_search._org_id_for_project_ids", return_value="org-a"),
        patch("local_rag.workspace.scoped_search.load_manifest", return_value=manifest),
        patch("local_rag.workspace.scoped_search.vectorstore.load") as mock_load,
        patch("local_rag.workspace.scoped_search.vectorstore.is_ready", return_value=True),
        patch("local_rag.workspace.scoped_search.vectorstore.status") as mock_status,
        patch("local_rag.workspace.scoped_search.execute_retrieval", return_value=ok_outcome),
        patch(
            "local_rag.workspace.scoped_search.request_manifest_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
        ),
        patch(
            "local_rag.workspace.scoped_search.runtime_snapshot_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
        ),
    ):
        mock_status.return_value = MagicMock(chunk_count=10)
        outcome = execute_scoped_search(["p1"], query="test", max_results=3)
    mock_load.assert_called_once()
    assert outcome.status in {"ok", "no_match"}


def test_registry_atomic_write_and_uninstall(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("local_rag.models.paths.local_models_root", lambda: tmp_path)
    monkeypatch.setattr("local_rag.models.local_registry.local_models_root", lambda: tmp_path)
    from local_rag.models.paths import model_local_dir

    src = tmp_path / "download-staging"
    src.mkdir(parents=True)
    (src / "config.json").write_text("{}", encoding="utf-8")
    register_model("BAAI/bge-base", src, sha256="abc")
    installed = model_local_dir("BAAI/bge-base")
    reg_path = tmp_path / "registry.json"
    assert reg_path.is_file()
    assert installed.is_dir()
    assert uninstall_model("BAAI/bge-base") is True
    assert not installed.exists()
    data = json.loads(reg_path.read_text(encoding="utf-8"))
    assert "BAAI/bge-base" not in data


def test_anthropic_llm_provider_name() -> None:
    client = AnthropicLLM()
    assert client.provider_name() == "anthropic"


def test_get_settings_emits_deprecation() -> None:
    get_settings.cache_clear()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        get_settings()
    assert any(issubclass(w.category, DeprecationWarning) for w in caught)
