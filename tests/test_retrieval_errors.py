"""Typed retrieval errors are raised before API outcome mapping."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.core.context import RAGContext
from local_rag.retrieval import _execute_retrieval_impl, execute_retrieval
from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError


def _mock_ctx() -> RAGContext:
    ctx = MagicMock(spec=RAGContext)
    ctx.config = MagicMock()
    ctx.config.retrieval = MagicMock()
    ctx.config.retrieval.confidence_threshold = 0.45
    ctx.config.retrieval.confidence_margin = 0.05
    ctx.config.retrieval.query_variant_mode = "smart"
    ctx.config.retrieval.rerank_instruction = "test"
    ctx.config.retrieval.rescue_mode = "off"
    ctx.config.retrieval.no_match_forensics_mode = "off"
    ctx.config.retrieval.query_routing_mode = "off"
    ctx.config.retrieval.multi_hop_mode = "off"
    ctx.config.retrieval.multi_hop_max_subqueries = 4
    ctx.config.retrieval.rescue_topn_multiplier = 2
    ctx.config.retrieval.rescue_variant_mode = "smart"
    ctx.config.retrieval.log_no_match_top_k = 5
    ctx.config.retrieval.log_no_match_snippet_chars = 200
    ctx.reranker = MagicMock()
    return ctx


def test_execute_retrieval_impl_raises_when_store_not_ready() -> None:
    with patch("local_rag.retrieval.vectorstore.is_ready", return_value=False):
        with pytest.raises(KBNotReadyError):
            _execute_retrieval_impl(query="q", max_results=3, ctx=_mock_ctx())


def test_execute_retrieval_impl_raises_when_store_empty() -> None:
    status = MagicMock()
    status.chunk_count = 0
    with patch("local_rag.retrieval.vectorstore.is_ready", return_value=True):
        with patch("local_rag.retrieval.vectorstore.status", return_value=status):
            with pytest.raises(EmptyKBError):
                _execute_retrieval_impl(query="q", max_results=3, ctx=_mock_ctx())


def test_execute_retrieval_maps_errors_to_legacy_status() -> None:
    with patch("local_rag.retrieval.vectorstore.is_ready", return_value=False):
        outcome = execute_retrieval(query="q", max_results=3, ctx=_mock_ctx())
    assert outcome.status == "kb_not_ready"
    assert outcome.results == []
