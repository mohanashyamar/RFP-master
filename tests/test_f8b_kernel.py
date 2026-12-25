"""F8b kernel: scoped search, Anthropic LLM, Settings deprecation."""

from __future__ import annotations

import warnings
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.providers.llm.anthropic import AnthropicLLM
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.settings import get_settings
from local_rag.workspace.scoped_search import execute_scoped_search


def test_execute_scoped_search_fanout_path() -> None:
    meta = RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False)
    ok_outcome = RetrievalOutcome(status="ok", message="ok", results=[], metadata=meta)
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "p1", "index": {}}
    registry = MagicMock()
    registry.is_org_stopped.return_value = False
    with (
        patch(
            "local_rag.org_registry.get_org_registry",
            return_value=registry,
            autospec=True,
        ),
        patch("local_rag.workspace.scoped_search.filter_project_ids_for_org", return_value=["p1"], autospec=True),
        patch("local_rag.workspace.scoped_search._org_id_for_project_ids", return_value="org-a", autospec=True),
        patch("local_rag.workspace.scoped_search.load_manifest", return_value=manifest, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.load", autospec=True) as mock_load,
        patch("local_rag.workspace.scoped_search.vectorstore.is_ready", return_value=True, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.status", autospec=True) as mock_status,
        patch("local_rag.workspace.scoped_search.execute_retrieval", return_value=ok_outcome, autospec=True),
        patch(
            "local_rag.workspace.scoped_search.request_manifest_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
            autospec=True,
        ),
        patch(
            "local_rag.workspace.scoped_search.runtime_snapshot_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
            autospec=True,
        ),
        patch(
            "local_rag.workspace.scoped_search.RuntimeSnapshot.from_manifest",
            return_value=MagicMock(),
            autospec=True,
        ),
        patch("local_rag.workspace.scoped_search.RAGContext.for_snapshot", return_value=MagicMock(), autospec=True),
    ):
        mock_status.return_value = MagicMock(chunk_count=10)
        outcome = execute_scoped_search(["p1"], query="test", max_results=3)
    mock_load.assert_called_once()
    assert outcome.status in {"ok", "no_match"}



def test_anthropic_llm_provider_name() -> None:
    client = AnthropicLLM()
    assert client.provider_name() == "anthropic"


def test_get_settings_emits_deprecation() -> None:
    get_settings.cache_clear()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        get_settings()
    assert any(issubclass(w.category, DeprecationWarning) for w in caught)
