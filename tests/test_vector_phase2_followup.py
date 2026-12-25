"""Phase 2 follow-up: BM25 sidecar, hybrid search, wipe, filters, revision sync."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from api.models import SearchRequest
from api.services.index_filter_bridge import index_filter_from_request
from local_rag.index.backends_extra import PgVectorBm25Backend
from local_rag.index.bm25_sidecar import Bm25SidecarBinding, reset_bm25_sidecar
from local_rag.index.types import SearchDiagnostics, SearchResult
from local_rag.index.wipe import wipe_vector_index


def test_index_filter_from_request_returns_native_ast() -> None:
    req = SearchRequest(query="test", filter_source="doc.pdf")
    filt = index_filter_from_request(req, org_id="org-a", project_scope="p1")
    assert filt is not None
    and_clause = filt.get("$and")
    assert isinstance(and_clause, list)
    assert {"org_id": {"$eq": "org-a"}} in and_clause
    assert {"project_id": {"$eq": "p1"}} in and_clause
    assert {"source": {"$eq": "doc.pdf"}} in and_clause


def test_bm25_sidecar_binding_search() -> None:
    binding = Bm25SidecarBinding()
    binding._bm25_payload = {
        "index": MagicMock(
            get_scores=lambda _q: [0.5, 0.0],
            get_batch_scores=lambda _q, indexes: [0.5 if i == 0 else 0.0 for i in indexes],
        ),
        "ids": ["c1", "c2"],
        "documents": ["hello world", "other"],
        "metadatas": [{"source": "a.txt"}, {"source": "b.txt"}],
        "tokenized": [["hello", "world"], ["other"]],
    }
    hits = binding.search_bm25("hello", 5)
    assert len(hits) == 1
    assert hits[0].document == "hello world"


def test_pgvector_backend_hybrid_search_uses_orchestrator() -> None:
    backend = PgVectorBm25Backend()
    fake_results = [SearchResult(document="d", source="s", doc_type="txt", page=1, vector_score=0.9)]
    fake_diag = SearchDiagnostics(variant_count=1, variant_failures=0, candidate_count=1)
    with patch(
        "local_rag.index.hybrid_search.run_hybrid_search",
        return_value=(fake_results, fake_diag),
        autospec=True,
    ) as mocked:
        results, diag = backend.hybrid_search("query", top_n=5)
    mocked.assert_called_once_with("query", top_n=5, where=None)
    assert results == fake_results
    assert diag == fake_diag


def test_wipe_vector_index_pgvector_calls_dense_wipe(tmp_path: Path) -> None:
    reset_bm25_sidecar()
    fake_store = MagicMock()
    fake_store.wipe_collection.return_value = 12
    manifest = SimpleNamespace(index={"backend": "pgvector"})
    with patch("local_rag.index.wipe._resolve_active_backend", return_value="pgvector", autospec=True), patch(
        "local_rag.index.dense.factory.resolve_runtime_dense_store",
        return_value=fake_store,
        autospec=True,
    ), patch("local_rag.runtime_config.state.get_request_manifest", return_value=manifest, autospec=True), patch(
        "local_rag.index.bm25_object_storage.delete_bm25_sidecar",
        autospec=True,
    ), patch("local_rag.config.active_vector_db_path", return_value=tmp_path, autospec=True), patch(
        "local_rag.config.active_collection_name",
        return_value="col-a",
        autospec=True,
    ):
        wipe_vector_index(db_path=tmp_path, org_id="org-1")
    fake_store.wipe_collection.assert_called_once_with(org_id="org-1")


def test_sync_revision_non_chroma_reloads_sidecar(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.vectorstore import revision

    monkeypatch.setattr(revision, "_last_synced_kb_revision", "old")
    monkeypatch.setattr(revision, "read_kb_revision_marker", lambda: "new")
    with patch("local_rag.index.registry.resolve_backend_name", return_value="pgvector", autospec=True), patch(
        "local_rag.index.bm25_sidecar.get_bm25_sidecar",
        autospec=True,
    ) as sidecar_mock, patch(
        "local_rag.retrieval.search_orchestrator.SearchOrchestrator",
        autospec=True,
    ) as orch_mock:
        assert revision.sync_vectorstore_if_kb_rebuilt_externally() is True
    sidecar_mock.return_value.reload_payload.assert_called_once()
    orch_mock.return_value.reload_providers.assert_called()
