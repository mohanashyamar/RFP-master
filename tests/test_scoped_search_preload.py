"""Scoped search loads vectorstore once per project in scope (fan-out)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.workspace.scoped_search import execute_scoped_search


def _org_registry_mock() -> MagicMock:
    registry = MagicMock()
    registry.is_org_stopped.return_value = False
    return registry


def test_execute_scoped_search_calls_vectorstore_load_per_project() -> None:
    meta = RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False)
    ok_outcome = RetrievalOutcome(status="ok", message="ok", results=[], metadata=meta)
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "a", "index": {}}
    load_calls: list[str] = []

    def fake_load() -> None:
        load_calls.append("load")

    with (
        patch(
            "local_rag.org_registry.get_org_registry",
            return_value=_org_registry_mock(),
            autospec=True,
        ),
        patch("local_rag.workspace.scoped_search.filter_project_ids_for_org", return_value=["a", "b"], autospec=True),
        patch("local_rag.workspace.scoped_search._org_id_for_project_ids", return_value="org-a", autospec=True),
        patch("local_rag.workspace.scoped_search.load_manifest", return_value=manifest, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.load", side_effect=fake_load, autospec=True),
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
        mock_status.return_value = MagicMock(chunk_count=5)
        execute_scoped_search(["a", "b"], query="q", max_results=3)
    assert len(load_calls) == 2
