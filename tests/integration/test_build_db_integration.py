"""Minimal real-Chroma ingest via build_database (no embedding model load)."""

from __future__ import annotations

from pathlib import Path

import pytest

chromadb = pytest.importorskip("chromadb")


class _StubEmbed:
    def __init__(self) -> None:
        self._dim = 8

    def __call__(self, input):  # noqa: A002 — Chroma EmbeddingFunction API
        return [[0.1] * self._dim for _ in input]

    def get_embedding_dimension(self) -> int:
        return self._dim


def test_build_database_writes_chunks_and_revision_marker(tmp_path, monkeypatch):
    db_dir = tmp_path / "vector_db"
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    sample = uploads / "note.txt"
    sample.write_text(
        "This is a sample document with enough characters to pass the minimum chunk gate for ingest.",
        encoding="utf-8",
    )
    monkeypatch.setenv("VECTOR_DB_PATH", str(db_dir))
    monkeypatch.setenv("COLLECTION_NAME", "integration_kb")
    monkeypatch.setenv("LOCAL_RAG_DEV_MODE", "1")
    monkeypatch.chdir(tmp_path)
    from local_rag.runtime_config.resolver import reload_runtime_config

    reload_runtime_config()
    monkeypatch.setattr(
        "local_rag.index.embedding_functions.ProviderBackedEmbeddingFunction",
        lambda *args, **kwargs: _StubEmbed(),
    )
    from local_rag.ingest.build_db import build_database
    from local_rag.vectorstore.revision import bump_kb_revision_marker, read_kb_revision_marker

    assert read_kb_revision_marker() == ""
    result = build_database([str(sample)], clean_first=True, formats=["txt"])
    assert result.added >= 1
    assert result.errors == []
    client = chromadb.PersistentClient(path=str(db_dir))
    coll = client.get_collection("integration_kb")
    assert coll.count() >= 1
    bump_kb_revision_marker()
    assert read_kb_revision_marker() != ""
