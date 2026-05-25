"""Lightweight Chroma binding tests (no SentenceTransformer)."""

from __future__ import annotations

import pytest

chromadb = pytest.importorskip("chromadb")


@pytest.fixture
def chroma_dir(tmp_path, monkeypatch):
    db_dir = tmp_path / "vector_db"
    db_dir.mkdir()
    monkeypatch.setenv("VECTOR_DB_PATH", str(db_dir))
    monkeypatch.setenv("COLLECTION_NAME", "test_coll")
    from local_rag.runtime_config.resolver import reload_runtime_config
    reload_runtime_config()
    return db_dir


def test_revision_marker_after_bump(chroma_dir):
    from local_rag.vectorstore.revision import bump_kb_revision_marker, read_kb_revision_marker

    assert read_kb_revision_marker() == ""
    bump_kb_revision_marker()
    assert read_kb_revision_marker() != ""


def test_chroma_collection_count(chroma_dir):
    client = chromadb.PersistentClient(path=str(chroma_dir))
    coll = client.create_collection(name="test_coll", metadata={"hnsw:space": "cosine"})
    coll.add(ids=["a"], documents=["hello world"], embeddings=[[0.1, 0.2, 0.3]])
    assert coll.count() == 1


def test_delete_by_source_via_manager(chroma_dir):
    from local_rag.vectorstore.chroma_binding import VectorStoreManager

    mgr = VectorStoreManager()
    client = chromadb.PersistentClient(path=str(chroma_dir))
    mgr._collection = client.create_collection(
        name="test_coll",
        metadata={"hnsw:space": "cosine"},
    )
    mgr._models_loaded = True
    mgr._collection.add(
        ids=["1"],
        documents=["doc"],
        metadatas=[{"source": "file.txt"}],
        embeddings=[[0.1, 0.2, 0.3]],
    )
    deleted = mgr.delete_by_source("file.txt")
    assert deleted == 1
    assert mgr.count() == 0
