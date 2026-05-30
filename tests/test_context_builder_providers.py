"""RAGContextBuilder provider dispatch from manifest."""

from __future__ import annotations

from local_rag.core.context_builder import RAGContextBuilder
from local_rag.core.rag_config import RAGConfig, ModelConfig, RetrievalConfig, IngestConfig, StorageConfig
from local_rag.providers.llm.anthropic import AnthropicLLM
from local_rag.providers.reranker.cross_encoder import CrossEncoderReranker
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


def test_builds_local_reranker_by_default() -> None:
    manifest = {
        "retrieval": {"rerank": {"provider": "local", "model": "BAAI/bge-reranker-base"}},
    }
    with (
        patch("local_rag.plugins.discovery.load_plugins", lambda: None),
        patch("local_rag.plugins.discovery.register_builtin_plugins", lambda: None),
    ):
        ctx = RAGContextBuilder.from_config(_minimal_config(), manifest=manifest)
    assert isinstance(ctx.reranker, CrossEncoderReranker)


def test_builds_local_reranker_when_manifest_says_cloud() -> None:
    """Any non-local manifest rerank provider falls back to CrossEncoder (cloud rerankers removed)."""
    manifest = {"retrieval": {"rerank": {"provider": "cloud"}}}
    with (
        patch("local_rag.plugins.discovery.load_plugins", lambda: None),
        patch("local_rag.plugins.discovery.register_builtin_plugins", lambda: None),
    ):
        ctx = RAGContextBuilder.from_config(_minimal_config(), manifest=manifest)
    assert isinstance(ctx.reranker, CrossEncoderReranker)


def test_builds_anthropic_llm_from_config() -> None:
    base = _minimal_config()
    cfg = RAGConfig(
        retrieval=base.retrieval,
        ingest=base.ingest,
        models=ModelConfig(llm_provider="anthropic"),
        storage=base.storage,
    )
    with (
        patch("local_rag.plugins.discovery.load_plugins", lambda: None),
        patch("local_rag.plugins.discovery.register_builtin_plugins", lambda: None),
    ):
        ctx = RAGContextBuilder.from_config(cfg, manifest={})
    assert isinstance(ctx.llm, AnthropicLLM)
