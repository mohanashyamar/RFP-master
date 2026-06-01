"""Vectorstore reloads via manager.load() on stale Chroma handle."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import chromadb.errors

from local_rag.vectorstore import VectorStoreManager


def test_stale_chroma_status_returns_not_ready_after_reload_fails() -> None:
    mgr = VectorStoreManager.__new__(VectorStoreManager)
    mgr._lock = __import__("threading").RLock()
    mgr._models_loaded = True
    mgr._collection = MagicMock()
    mgr._source_files = []
    mgr._selected_embedding_model = "BAAI/bge-m3"
    mgr._dimension_mismatch_message = ""
    mgr._collection.count.side_effect = chromadb.errors.NotFoundError("missing")
    with patch.object(mgr, "_load_unlocked", return_value=False):
        kb = mgr.status()
    assert kb.ready is False
    assert kb.chunk_count == 0
    assert "missing" in (kb.message or "").lower() or "ingest" in (kb.message or "").lower()


def test_stale_chroma_query_calls_self_load() -> None:
    mgr = VectorStoreManager.__new__(VectorStoreManager)
    mgr._lock = MagicMock()
    mgr._lock.__enter__ = lambda: None
    mgr._lock.__exit__ = lambda *args: None
    mgr._collection = MagicMock()
    mgr._embed_fn_query = lambda texts: [[0.1]]
    mgr._collection.query.side_effect = [
        chromadb.errors.NotFoundError("stale"),
        {"documents": [[]], "metadatas": [[]], "distances": [[]]},
    ]
    with patch.object(mgr, "load", return_value=True) as load_mock:
        mgr._search_collection_unlocked(["query"], n_results=3)
    load_mock.assert_called_once()
