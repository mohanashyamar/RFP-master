"""Ingest pipeline structured logging."""

from __future__ import annotations

from local_rag.core.rag_config import IngestConfig, ModelConfig, RAGConfig, RetrievalConfig, StorageConfig
from local_rag.ingest.pipeline_log import (
    log_ingest_pipeline_start,
    log_step1_embedding_provider,
)


def _minimal_cfg(tmp_path) -> RAGConfig:
    root = tmp_path / "proj"
    root.mkdir()
    return RAGConfig(
        retrieval=RetrievalConfig(preset="recommended"),
        ingest=IngestConfig(chunk_size_tokens=256, chunk_overlap_tokens=32),
        models=ModelConfig(
            embedding_model="BAAI/bge-small-en-v1.5",
            reranker_model="BAAI/bge-reranker-base",
        ),
        storage=StorageConfig(
            project_root=root,
            log_dir=root / "logs",
            vector_db_path=root / "vector_db",
            knowledge_base_path=root / "kb",
            collection_name="test_kb",
        ),
    )


def test_pipeline_start_logs_models_and_chunking(tmp_path, capsys) -> None:
    cfg = _minimal_cfg(tmp_path)
    log_ingest_pipeline_start(cfg, clean_first=False, allowed_exts=None, project_id="lib-1")
    text = capsys.readouterr().err
    assert "BAAI/bge-small-en-v1.5" in text
    assert "BAAI/bge-reranker-base" in text
    assert "256 tokens" in text
    assert "lib-1" in text
    assert "test_kb" in text


def test_step1_logs_embedding_endpoint(tmp_path, capsys, monkeypatch) -> None:
    cfg = _minimal_cfg(tmp_path)
    monkeypatch.setenv("EMBEDDING_SERVER_URL", "http://embed.test")
    monkeypatch.setenv("EMBEDDING_SERVER_ENDPOINT", "/embed")

    class _Fn:
        def dimension(self) -> int:
            return 384

    log_step1_embedding_provider(cfg, _Fn())
    text = capsys.readouterr().err
    assert "http://embed.test/embed" in text
    assert "[1/5]" in text
