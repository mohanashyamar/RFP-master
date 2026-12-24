"""HttpCrossEncoderReranker implements the Reranker protocol via model-server HTTP."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.index.types import SearchResult
from local_rag.providers.reranker.http_cross_encoder import HttpCrossEncoderReranker


def test_rerank_accepts_search_result_protocol_kwargs() -> None:
    hit = SearchResult(
        document="doc text",
        source="s.pdf",
        doc_type="pdf",
        page=1,
        vector_score=0.5,
        rerank_text="short passage",
    )
    reranker = HttpCrossEncoderReranker("BAAI/bge-reranker-v2-m3")
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {"results": [{"index": 0, "score": 0.91}]}
    mock_client = MagicMock()
    mock_client.__enter__ = MagicMock(return_value=mock_client)
    mock_client.__exit__ = MagicMock(return_value=False)
    mock_client.post.return_value = mock_response
    with patch.object(reranker, "_base_url", "http://127.0.0.1:9002"), patch(
        "local_rag.providers.reranker.http_cross_encoder.httpx.Client",
        return_value=mock_client,
    ):
        ranked = reranker.rerank(
            "query",
            [hit],
            1,
            instruction="test",
            rerank_query="focused query",
        )
    assert len(ranked) == 1
    assert ranked[0].rerank_score == 0.91
    payload = mock_client.post.call_args.kwargs["json"]
    assert payload["query"] == "focused query"
    assert payload["documents"] == ["short passage"]


def test_rerank_raises_when_model_server_fails() -> None:
    hit = SearchResult(
        document="doc text",
        source="s.pdf",
        doc_type="pdf",
        page=1,
        vector_score=0.5,
    )
    reranker = HttpCrossEncoderReranker("BAAI/bge-reranker-v2-m3")
    mock_client = MagicMock()
    mock_client.__enter__ = MagicMock(return_value=mock_client)
    mock_client.__exit__ = MagicMock(return_value=False)
    mock_client.post.side_effect = RuntimeError("connection refused")
    with patch.object(reranker, "_base_url", "http://127.0.0.1:9002"), patch(
        "local_rag.providers.reranker.http_cross_encoder.httpx.Client",
        return_value=mock_client,
    ):
        try:
            reranker.rerank("query", [hit], 1)
        except RuntimeError as exc:
            assert "rerank failed" in str(exc).lower()
        else:
            raise AssertionError("expected rerank failure to raise")
