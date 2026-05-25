"""F8b kernel: scoped search, model registry, Anthropic LLM, Settings deprecation."""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.index.types import SearchResult
from local_rag.models.local_registry import register_model, uninstall_model
from local_rag.providers.llm.anthropic import AnthropicLLM
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.settings import get_settings
from local_rag.workspace.scoped_search import (
    ScopedSearchSummary,
    _aggregate_scoped_status,
    execute_scoped_search,
)


def _outcome(status: str, *, results: list | None = None) -> RetrievalOutcome:
    meta = RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False)
    return RetrievalOutcome(status=status, message=status, results=results or [], metadata=meta)


def test_aggregate_scoped_status_prefers_ok() -> None:
    outcomes = [
        ("a", _outcome("no_match")),
        ("b", _outcome("ok", results=[MagicMock()])),
    ]
    status, message = _aggregate_scoped_status(outcomes)
    assert status == "ok"
    assert "1 of 2" in message


def test_execute_scoped_search_global_cap_and_summary() -> None:
    hit = SearchResult("doc", "s.pdf", "pdf", 1, 0.9, rerank_score=0.9)

    def fake_search(_scoped, pid: str, _q: str, _n: int, _w) -> tuple[str, RetrievalOutcome]:
        return pid, _outcome("ok", results=[hit])

    with patch("local_rag.workspace.scoped_search._search_one_project", side_effect=fake_search):
        outcome = execute_scoped_search(
            ["p1", "p2"],
            query="test",
            max_results=1,
            per_project_max=5,
            max_workers=1,
        )
    assert len(outcome.hits) == 1
    assert outcome.summary is not None
    assert outcome.summary.projects_ok == 2
    assert outcome.summary.projects_searched == 2


def test_registry_atomic_write_and_uninstall(tmp_path, monkeypatch) -> None:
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
