"""Integration: retrieval orchestration with mocked index (no model download)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from local_rag.core.context import RAGContext
from local_rag.core.config_builder import from_values
from local_rag.config import PROJECT_ROOT
from local_rag.index.backend import ChromaBm25Backend
from local_rag.index.types import SearchResult
from local_rag.providers.llm.openai_compat import OpenAICompatLLM
from local_rag.retrieval import RetrievalOutcome, execute_retrieval


class RetrievalPipelineIntegrationTest(unittest.TestCase):
    @patch("local_rag.retrieval.vectorstore.search_with_diagnostics")
    @patch("local_rag.retrieval.vectorstore.expand_query_for_search")
    @patch("local_rag.retrieval.vectorstore.status")
    @patch("local_rag.retrieval.vectorstore.is_ready", return_value=True)
    def test_execute_retrieval_returns_ranked_results(
        self,
        _ready: MagicMock,
        mock_status: MagicMock,
        mock_expand: MagicMock,
        mock_search: MagicMock,
    ) -> None:
        mock_status.return_value = MagicMock(chunk_count=10)
        mock_expand.return_value = MagicMock(
            original="security policy",
            rerank_query="security policy",
            search_variants=["security policy"],
        )
        candidate = SearchResult(
            document="We maintain ISO 27001.",
            source="policy.pdf",
            doc_type="PDF",
            page=1,
            vector_score=0.9,
        )
        mock_search.return_value = ([candidate], MagicMock(variant_count=1, variant_failures=0, candidate_count=1))
        ranked = SearchResult(
            document=candidate.document,
            source=candidate.source,
            doc_type=candidate.doc_type,
            page=candidate.page,
            vector_score=candidate.vector_score,
            rerank_score=0.92,
        )
        mock_reranker = MagicMock()
        mock_reranker.rerank.return_value = [ranked]
        cfg = from_values({"RETRIEVAL_CONFIDENCE_THRESHOLD": "0.01"}, PROJECT_ROOT)
        ctx = RAGContext(
            config=cfg,
            index_backend=ChromaBm25Backend(),
            reranker=mock_reranker,
            llm=OpenAICompatLLM(),
        )
        outcome = execute_retrieval(query="security policy", max_results=5, ctx=ctx)
        self.assertIsInstance(outcome, RetrievalOutcome)
        self.assertEqual(outcome.status, "ok")
        self.assertEqual(len(outcome.results), 1)
        self.assertEqual(outcome.results[0].source, "policy.pdf")


if __name__ == "__main__":
    unittest.main()
