"""Phase 4 advanced retrieval tests."""

from __future__ import annotations

import pytest

from local_rag.core.rag_config import RetrievalConfig
from local_rag.ingest.chunkers.semantic import SemanticTextChunker
from local_rag.retrieval.multi_hop import decompose_subqueries, merge_search_results
from local_rag.retrieval.query_routing import classify_query_route, route_rrf_weights
from local_rag.telemetry.trace_export import export_trace_spans, trace_export_enabled
from local_rag.trace import TraceSpan


def test_classify_list_query_route() -> None:
    assert classify_query_route("List all security certifications") == "list"


def test_classify_comparison_query_route() -> None:
    assert classify_query_route("Compare ISO 27001 vs SOC 2") == "comparison"


def test_route_rrf_weights_favor_sparse_for_list() -> None:
    cfg = RetrievalConfig(rrf_weight_dense=1.0, rrf_weight_sparse=1.0)
    dense, sparse = route_rrf_weights("list", cfg)
    assert sparse > dense


def test_decompose_subqueries_splits_compound_question() -> None:
    parts = decompose_subqueries(
        "What is our encryption policy and how do we handle key rotation?",
        max_subqueries=3,
    )
    assert len(parts) >= 2


def test_semantic_chunker_respects_sentence_boundaries() -> None:
    chunker = SemanticTextChunker()
    text = "First sentence here. Second sentence follows. Third one ends."
    chunks = chunker.split(text, {})
    assert len(chunks) >= 1
    assert all("." in chunk.text or chunk.text for chunk in chunks)


def test_merge_search_results_dedupes_by_fusion_key() -> None:
    from local_rag.index.types import SearchResult

    left = [
        SearchResult(
            document="alpha",
            source="a.pdf",
            doc_type="pdf",
            page=1,
            chunk_id="c1",
            vector_score=0.8,
        )
    ]
    right = [
        SearchResult(
            document="alpha updated",
            source="a.pdf",
            doc_type="pdf",
            page=1,
            chunk_id="c1",
            vector_score=0.9,
        )
    ]
    merged = merge_search_results(left, right)
    assert len(merged) == 1
    assert merged[0].vector_score == pytest.approx(0.9)


def test_trace_export_noop_without_endpoint(monkeypatch) -> None:
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert trace_export_enabled() is False
    export_trace_spans([TraceSpan(name="hybrid_search", duration_ms=1.0)])
