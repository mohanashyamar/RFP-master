"""Retrieval-only generation (no LLM synthesis)."""

from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from local_rag.generation.pipeline import GenerationPipeline
from local_rag.retrieval import RetrievalOutcome, RetrievalMetadata


class TestRetrievalOnly(unittest.IsolatedAsyncioTestCase):
    async def test_skips_llm_when_generation_disabled(self) -> None:
        mock_result = MagicMock()
        mock_result.document = "chunk text"
        mock_result.source = "doc.pdf"
        mock_result.doc_type = "pdf"
        mock_result.page = "1"
        mock_result.vector_score = 0.9
        mock_result.rerank_score = 0.8
        mock_result.chunk_id = "c1"
        outcome = RetrievalOutcome(
            status="ok",
            message="",
            results=[mock_result],
            metadata=RetrievalMetadata(
                variant_count=1,
                variant_failures=0,
                candidate_count=1,
                rerank_count=1,
                source_count=1,
                retrieval_ms=1.0,
                rerank_ms=1.0,
                total_ms=2.0,
                top_score=0.8,
                used_rescue=False,
            ),
        )
        manifest = {
            "project_id": "demo",
            "generation": {"enabled": False},
        }
        pipeline = GenerationPipeline(manifest)
        with patch(
            "local_rag.generation.pipeline.execute_retrieval",
            return_value=outcome,
        ):
            with patch("local_rag.generation.pipeline.llm.generate_async", new_callable=AsyncMock) as mock_llm:
                result = await pipeline.retrieve_and_generate(question="test query")
        self.assertIsNone(result.answer)
        self.assertEqual(len(result.outcome.results), 1)
        self.assertEqual(result.generation_ms, 0.0)
        mock_llm.assert_not_called()


if __name__ == "__main__":
    unittest.main()
