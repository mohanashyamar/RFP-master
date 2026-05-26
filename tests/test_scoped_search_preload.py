"""Scoped search loads vectorstore once per org-unified query (H-09)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.workspace.scoped_search import execute_scoped_search


def test_execute_scoped_search_calls_vectorstore_load_once() -> None:
    meta = RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False)
    ok_outcome = RetrievalOutcome(status="ok", message="ok", results=[], metadata=meta)
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "a", "index": {}}
    load_calls: list[str] = []

    def fake_load() -> None:
        load_calls.append("load")

    with (
        patch("local_rag.workspace.scoped_search.require_org_id", return_value="org-a"),
        patch("local_rag.workspace.scoped_search.filter_project_ids_for_org", return_value=["a", "b"]),
        patch("local_rag.workspace.scoped_search._org_id_for_project_ids", return_value="org-a"),
        patch("local_rag.workspace.scoped_search.load_manifest", return_value=manifest),
        patch("local_rag.workspace.scoped_search.vectorstore.load", side_effect=fake_load),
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
        mock_status.return_value = MagicMock(chunk_count=5)
        execute_scoped_search(["a", "b"], query="q", max_results=3)
    assert len(load_calls) == 1
