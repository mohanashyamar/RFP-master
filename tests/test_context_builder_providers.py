"""RAGContextBuilder provider dispatch from manifest."""

from __future__ import annotations

import pytest
from local_rag.core.context_builder import RAGContextBuilder
from local_rag.core.rag_config import RAGConfig, ModelConfig, RetrievalConfig, IngestConfig, StorageConfig
from local_rag.providers.lazy_providers import LazyLLM, LazyReranker
from local_rag.providers.reranker.http_cross_encoder import HttpCrossEncoderReranker
from pathlib import Path
from unittest.mock import patch


def _minimal_config() -> RAGConfig:
    root = Path(".")
    return RAGConfig(
        retrieval=RetrievalConfig(),
        ingest=IngestConfig(),
        models=ModelConfig(),
        storage=StorageConfig(
            project_root=root,
            log_dir=root / "logs",
            vector_db_path=root / "vector_db",
            knowledge_base_path=root / "data",
        ),
    )


def test_builds_http_reranker_when_server_url_set() -> None:
    manifest = {
        "retrieval": {"rerank": {"provider": "local", "model": "BAAI/bge-reranker-v2-m3"}},
    }
    with (
        patch("local_rag.providers.factory.resolve_reranker_server_url", return_value="http://model-server:8002"),
        patch("local_rag.plugins.discovery.load_plugins", lambda: None),
        patch("local_rag.plugins.discovery.register_builtin_plugins", lambda: None),
    ):
        ctx = RAGContextBuilder.from_config(_minimal_config(), manifest=manifest)
    assert isinstance(ctx.reranker, LazyReranker)
    assert ctx.reranker.preload()
    assert isinstance(ctx.reranker._delegate, HttpCrossEncoderReranker)


def test_defers_reranker_error_until_preload() -> None:
    manifest = {"retrieval": {"rerank": {"provider": "local"}}}
    with (
        patch("local_rag.providers.factory.resolve_reranker_server_url", return_value=None),
        patch("os.getenv", return_value=""),
        patch("local_rag.plugins.discovery.load_plugins", lambda: None),
        patch("local_rag.plugins.discovery.register_builtin_plugins", lambda: None),
    ):
        ctx = RAGContextBuilder.from_config(_minimal_config(), manifest=manifest)
    assert isinstance(ctx.reranker, LazyReranker)
    assert ctx.reranker.preload() is False


def test_context_builder_defers_cohere_env_boot_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RERANKER_INFERENCE_PROVIDER", "cohere_cloud")
    monkeypatch.delenv("COHERE_API_KEY", raising=False)
    with (
        patch("local_rag.providers.factory.resolve_reranker_server_url", return_value="http://model-server:8002"),
        patch("local_rag.plugins.discovery.load_plugins", lambda: None),
        patch("local_rag.plugins.discovery.register_builtin_plugins", lambda: None),
    ):
        ctx = RAGContextBuilder.from_config(_minimal_config(), manifest={})
    assert isinstance(ctx.reranker, LazyReranker)


def test_builds_anthropic_llm_from_config() -> None:
    base = _minimal_config()
    cfg = RAGConfig(
        retrieval=base.retrieval,
        ingest=base.ingest,
        models=ModelConfig(llm_provider="anthropic"),
        storage=base.storage,
    )
    with (
        patch("local_rag.providers.factory.resolve_reranker_server_url", return_value="http://model-server:8002"),
        patch("local_rag.plugins.discovery.load_plugins", lambda: None),
        patch("local_rag.plugins.discovery.register_builtin_plugins", lambda: None),
    ):
        ctx = RAGContextBuilder.from_config(cfg, manifest={})
    assert isinstance(ctx.llm, LazyLLM)
