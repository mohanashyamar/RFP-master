"""Jina Cloud embedding/rerank providers and factory dispatch."""

from __future__ import annotations

from unittest.mock import MagicMock, patch, patch

import pytest

from local_rag.index.types import SearchResult
from local_rag.providers.embedding.jina_cloud import JinaCloudEmbeddingProvider
from local_rag.providers.factory import build_embedding_provider_for_model, build_reranker
from local_rag.providers.inference_backend import jina_cloud_model_id
from local_rag.providers.reranker.jina_cloud import JinaCloudReranker


def test_jina_cloud_model_id_from_catalog() -> None:
    assert jina_cloud_model_id("jinaai/jina-embeddings-v3") == "jina-embeddings-v3"
    assert jina_cloud_model_id("jinaai/jina-embeddings-v5-text-small") == "jina-embeddings-v5-text-small"


def test_factory_dispatches_jina_cloud_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JINA_API_KEY", "test-key")
    monkeypatch.setenv("EMBEDDING_INFERENCE_PROVIDER", "jina_cloud")
    monkeypatch.delenv("EMBEDDING_SERVER_URL", raising=False)
    monkeypatch.delenv("MODEL_SERVER_EMBED_URL", raising=False)
    provider = build_embedding_provider_for_model(
        "jinaai/jina-embeddings-v3",
        manifest={"embedding": {"provider": "jina_cloud"}},
    )
    assert isinstance(provider, JinaCloudEmbeddingProvider)


def test_factory_dispatches_http_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_INFERENCE_PROVIDER", "model_server")
    monkeypatch.delenv("JINA_API_KEY", raising=False)
    monkeypatch.setenv("MODEL_SERVER_EMBED_URL", "http://embed-server:8002")
    provider = build_embedding_provider_for_model("BAAI/bge-m3")
    from local_rag.providers.embedding.http_inference import HttpEmbeddingProvider

    assert isinstance(provider, HttpEmbeddingProvider)


def test_validate_embedding_route_accepts_jina_cloud(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.models.routing import validate_embedding_route_for_ingest

    monkeypatch.setenv("JINA_API_KEY", "test-key")
    monkeypatch.delenv("EMBEDDING_SERVER_URL", raising=False)
    with patch(
        "local_rag.models.routing.embedding_inference_configured",
        return_value=True,
    ):
        assert validate_embedding_route_for_ingest("jinaai/jina-embeddings-v5-text-small") is None


def test_jina_cloud_embedding_posts_task_and_parses_vectors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JINA_API_KEY", "test-key")

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "data": [
                    {"embedding": [0.1, 0.2], "index": 0},
                    {"embedding": [0.3, 0.4], "index": 1},
                ],
                "usage": {"total_tokens": 12},
            }

    captured: dict = {}

    class FakeClient:
        def __init__(self, timeout: float) -> None:
            captured["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url: str, json: dict, headers: dict) -> FakeResponse:
            captured["url"] = url
            captured["json"] = json
            captured["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr("local_rag.providers.embedding.pooled_http.httpx.Client", FakeClient)
    provider = JinaCloudEmbeddingProvider("jinaai/jina-embeddings-v3")
    vectors = provider.embed_documents(["doc one", "doc two"])
    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert captured["json"]["task"] == "retrieval.passage"
    assert captured["json"]["model"] == "jina-embeddings-v3"
    assert captured["headers"]["Authorization"] == "Bearer test-key"


def test_jina_cloud_rerank_parses_relevance_score(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JINA_API_KEY", "test-key")

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "results": [
                    {"index": 1, "relevance_score": 0.91},
                    {"index": 0, "relevance_score": 0.42},
                ],
            }

    class FakeClient:
        def __init__(self, timeout: float) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url: str, json: dict, headers: dict) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr("local_rag.providers.reranker.jina_cloud.httpx.Client", FakeClient)
    reranker = JinaCloudReranker("jinaai/jina-reranker-v3")
    candidates = [
        SearchResult(document="a", source="s", doc_type="txt", page=1, vector_score=0.5, rerank_text="a"),
        SearchResult(document="b", source="s", doc_type="txt", page=1, vector_score=0.4, rerank_text="b"),
    ]
    hits = reranker.rerank("query", candidates, top_n=2)
    assert len(hits) == 2
    assert hits[0].document == "b"
    assert hits[0].rerank_score == pytest.approx(0.91)


def test_build_reranker_jina_cloud(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.core.rag_config import ModelConfig, RAGConfig, RetrievalConfig, IngestConfig, StorageConfig
    from pathlib import Path

    monkeypatch.setenv("JINA_API_KEY", "test-key")
    cfg = RAGConfig(
        retrieval=RetrievalConfig(),
        ingest=IngestConfig(),
        models=ModelConfig(reranker_model="jinaai/jina-reranker-v3"),
        storage=StorageConfig(
            project_root=Path("."),
            log_dir=Path("logs"),
            vector_db_path=Path("vector_db"),
            knowledge_base_path=Path("kb"),
        ),
    )
    manifest = {"retrieval": {"rerank": {"provider": "jina_cloud", "model": "jinaai/jina-reranker-v3"}}}
    reranker = build_reranker(manifest, cfg)
    assert isinstance(reranker, JinaCloudReranker)
    assert reranker.is_ready()
