"""VectorStoreManager public index mutation methods."""

from __future__ import annotations

import threading
from unittest.mock import MagicMock

from local_rag.vectorstore import VectorStoreManager


def test_delete_by_source_returns_count() -> None:
    mgr = VectorStoreManager.__new__(VectorStoreManager)
    mgr._lock = threading.RLock()
    coll = MagicMock()
    coll.count.side_effect = [10, 7]
    mgr._collection = coll
    deleted = mgr.delete_by_source("file.pdf")
    coll.delete.assert_called_once_with(where={"source": {"$eq": "file.pdf"}})
    assert deleted == 3


def test_reset_binding_clears_handles() -> None:
    mgr = VectorStoreManager.__new__(VectorStoreManager)
    mgr._lock = threading.RLock()
    mgr._collection = MagicMock()
    mgr._bm25_payload = {"ids": []}
    mgr._source_files = ["a.pdf"]
    mgr._models_loaded = True
    mgr._bound_fingerprint = ("a", "b", "c")
    mgr._embed_fn_doc = MagicMock()
    mgr._embed_fn_query = MagicMock()
    mgr.reset_binding()
    assert mgr._collection is None
    assert mgr._bm25_payload is None
    assert mgr._models_loaded is False
