"""Cohere Cloud embedding/rerank providers and factory dispatch."""

from __future__ import annotations

import pytest

from local_rag.index.types import SearchResult
from local_rag.providers.embedding.cohere_cloud import CohereCloudEmbeddingProvider
from local_rag.providers.factory import build_embedding_provider_for_model, build_reranker
from local_rag.providers.inference_backend import cohere_cloud_model_id
from local_rag.providers.reranker.cohere_cloud import CohereCloudReranker


def test_cohere_cloud_model_id_from_catalog() -> None:
    assert cohere_cloud_model_id("cohere/embed-v4.0") == "embed-v4.0"
    assert cohere_cloud_model_id("cohere/rerank-v3.5") == "rerank-v3.5"


def test_factory_dispatches_cohere_cloud_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COHERE_API_KEY", "test-key")
    monkeypatch.setenv("EMBEDDING_INFERENCE_PROVIDER", "cohere_cloud")
    monkeypatch.delenv("EMBEDDING_SERVER_URL", raising=False)
    monkeypatch.delenv("MODEL_SERVER_EMBED_URL", raising=False)
    provider = build_embedding_provider_for_model(
        "cohere/embed-v4.0",
        manifest={"embedding": {"provider": "cohere_cloud"}},
    )
    assert isinstance(provider, CohereCloudEmbeddingProvider)


def test_factory_dispatches_cohere_cloud_reranker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COHERE_API_KEY", "test-key")
    monkeypatch.setenv("RERANKER_INFERENCE_PROVIDER", "cohere_cloud")
    monkeypatch.delenv("RERANKER_SERVER_URL", raising=False)
    from pathlib import Path

    from local_rag.core.rag_config import IngestConfig, ModelConfig, RAGConfig, RetrievalConfig, StorageConfig

    cfg = RAGConfig(
        models=ModelConfig(
            reranker_model="cohere/rerank-v3.5",
            reranker_inference_provider="cohere_cloud",
        ),
        storage=StorageConfig(
            project_root=Path("."),
            log_dir=Path("logs"),
            vector_db_path=Path("vector_db"),
            knowledge_base_path=Path("knowledge_base"),
        ),
        retrieval=RetrievalConfig(),
        ingest=IngestConfig(),
    )
    manifest = {"retrieval": {"rerank": {"provider": "cohere_cloud"}}}
    reranker = build_reranker(manifest, cfg)
    assert isinstance(reranker, CohereCloudReranker)


def test_cohere_cloud_embedding_posts_input_type(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COHERE_API_KEY", "test-key")
    captured: dict = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"embeddings": {"float": [[0.1, 0.2]]}}

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url: str, json: dict, headers: dict) -> FakeResponse:
            captured["url"] = url
            captured["json"] = json
            captured["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr("local_rag.providers.embedding.cohere_cloud.httpx.Client", FakeClient)
    provider = CohereCloudEmbeddingProvider("cohere/embed-v4.0")
    vectors = provider.embed_query("hello")
    assert vectors == [0.1, 0.2]
    assert captured["json"]["input_type"] == "search_query"
    assert captured["json"]["model"] == "embed-v4.0"
    assert captured["headers"]["Authorization"] == "Bearer test-key"


def test_cohere_cloud_rerank_parses_relevance_score(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COHERE_API_KEY", "test-key")

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"results": [{"index": 1, "relevance_score": 0.91}]}

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url: str, json: dict, headers: dict) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr("local_rag.providers.reranker.cohere_cloud.httpx.Client", FakeClient)
    reranker = CohereCloudReranker("cohere/rerank-v3.5")
    candidates = [
        SearchResult(document="a", source="s", doc_type="txt", page=1, vector_score=0.5, rerank_text="a"),
        SearchResult(document="b", source="s", doc_type="txt", page=1, vector_score=0.4, rerank_text="b"),
    ]
    out = reranker.rerank("query", candidates, top_n=1)
    assert len(out) == 1
    assert out[0].document == "b"
    assert out[0].rerank_score == pytest.approx(0.91)
