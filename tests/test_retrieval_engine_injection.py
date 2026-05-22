"""execute_retrieval uses injected Reranker from RAGContext."""

from __future__ import annotations

from dataclasses import dataclass, field
from unittest.mock import MagicMock, patch

from local_rag.core.context import RAGContext
from local_rag.core.config_builder import from_values
from local_rag.config import PROJECT_ROOT
from local_rag.index.backend import ChromaBm25Backend
from local_rag.index.types import SearchDiagnostics, SearchResult
from local_rag.providers.llm.openai_compat import OpenAICompatLLM
from local_rag.retrieval import execute_retrieval


@dataclass
class _RecordingReranker:
    calls: list[str] = field(default_factory=list)

    def rerank(self, query: str, candidates: list, top_n: int, **kwargs) -> list:
        self.calls.append(query)
        for item in candidates:
            item.rerank_score = 0.95
        return candidates[:top_n]

    def is_ready(self) -> bool:
        return True

    def preload(self) -> bool:
        return True


@patch("local_rag.retrieval.vectorstore.search_with_diagnostics")
@patch("local_rag.retrieval.vectorstore.expand_query_for_search")
@patch("local_rag.retrieval.vectorstore.status")
@patch("local_rag.retrieval.vectorstore.is_ready", return_value=True)
def test_execute_retrieval_calls_ctx_reranker(
    _ready: MagicMock,
    mock_status: MagicMock,
    mock_expand: MagicMock,
    mock_search: MagicMock,
) -> None:
    hit = SearchResult(
        document="doc",
        source="a.pdf",
        doc_type="pdf",
        page=1,
        vector_score=0.9,
    )
    mock_status.return_value = MagicMock(chunk_count=1)
    mock_expand.return_value = MagicMock(
        original="hello",
        rerank_query="hello",
        search_variants=["hello"],
    )
    mock_search.return_value = (
        [hit],
        SearchDiagnostics(variant_count=1, variant_failures=0, candidate_count=1),
    )
    rec = _RecordingReranker()
    cfg = from_values({"RETRIEVAL_CONFIDENCE_THRESHOLD": "0.01"}, PROJECT_ROOT)
    ctx = RAGContext(
        config=cfg,
        index_backend=ChromaBm25Backend(),
        reranker=rec,
        llm=OpenAICompatLLM(),
    )
    outcome = execute_retrieval(query="hello", max_results=3, ctx=ctx)
    assert rec.calls == ["hello"]
    assert outcome.status == "ok"
    assert len(outcome.results) == 1
