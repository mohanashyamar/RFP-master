"""Strict HTTP-mode Chroma binding tests."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


def test_revision_marker_after_bump():
    from local_rag.vectorstore.revision import bump_kb_revision_marker, read_kb_revision_marker

    before = read_kb_revision_marker()
    bump_kb_revision_marker()
    after = read_kb_revision_marker()
    assert after != ""
    assert after != before


def test_chroma_binding_load_uses_http_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    monkeypatch.setenv("CHROMA_PORT", "8000")
    from local_rag.vectorstore.chroma_binding import VectorStoreManager

    manager = VectorStoreManager()
    fake_collection = MagicMock()
    fake_collection.count.return_value = 0
    fake_client = MagicMock()
    with (
        patch("local_rag.models.routing.resolve_embedding_server_url", return_value="http://model:8002"),
        patch("local_rag.vectorstore.chroma_binding.load_provider_embedding_functions", return_value=(MagicMock(), MagicMock())),
        patch("local_rag.vectorstore.chroma_client.create_chroma_client", return_value=fake_client) as create_client,
        patch("local_rag.vectorstore.chroma_binding.open_or_create_collection", return_value=fake_collection),
        patch("local_rag.vectorstore.chroma_binding.validate_stored_dimensions", return_value=""),
        patch("local_rag.index.bm25_store_backend.resolve_bm25_store") as resolve_bm25_store,
        patch("local_rag.vectorstore.chroma_binding.list_source_files", return_value=[]),
        patch("local_rag.vectorstore.chroma_binding.mark_kb_revision_synced"),
        patch("local_rag.providers.embedding.http_inference.HttpEmbeddingProvider", return_value=MagicMock()),
    ):
        resolve_bm25_store.return_value.load_payload.return_value = None
        assert manager._load_unlocked() is True
    assert create_client.call_count == 1


def test_delete_by_source_via_manager():
    from local_rag.vectorstore.chroma_binding import VectorStoreManager

    mgr = VectorStoreManager()
    mgr._collection = MagicMock()
    mgr._collection.get.return_value = {"ids": ["1"]}
    mgr._collection.count.side_effect = [1, 0]
    mgr._models_loaded = True
    deleted = mgr.delete_by_source("file.txt")
    assert deleted == 1
    mgr._collection.delete.assert_called_once_with(where={"source": {"$eq": "file.txt"}})
