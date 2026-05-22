"""Vectorstore reloads via manager.load() on stale Chroma handle."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import chromadb.errors

from local_rag.vectorstore import VectorStoreManager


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
