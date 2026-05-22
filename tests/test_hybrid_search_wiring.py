"""ChromaBm25Backend.hybrid_search delegates to vectorstore."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.index.backend import ChromaBm25Backend
from local_rag.index.types import SearchDiagnostics, SearchResult


def test_chroma_backend_hybrid_search() -> None:
    backend = ChromaBm25Backend()
    fake_results = [SearchResult(document="d", source="s", doc_type="txt", page=1, vector_score=0.9)]
    fake_diag = SearchDiagnostics(variant_count=1, variant_failures=0, candidate_count=1)
    with patch(
        "local_rag.vectorstore.hybrid_search",
        return_value=(fake_results, fake_diag),
    ) as mocked:
        results, diag = backend.hybrid_search("query", top_n=5)
    mocked.assert_called_once_with("query", top_n=5, where=None)
    assert results == fake_results
    assert diag == fake_diag
