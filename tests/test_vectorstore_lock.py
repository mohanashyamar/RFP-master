"""Vectorstore load/search mutual exclusion."""

from __future__ import annotations

import threading
from unittest.mock import MagicMock, patch

from local_rag.vectorstore import VectorStoreManager


def test_concurrent_load_and_search_no_crash() -> None:
    mgr = VectorStoreManager()
    mgr._models_loaded = True
    mgr._collection = MagicMock()
    mgr._collection.count.return_value = 1
    mgr._collection.query.return_value = {
        "documents": [[]],
        "metadatas": [[]],
        "distances": [[]],
        "ids": [[]],
    }
    mgr._embed_fn_query = lambda texts: [[0.1, 0.2]]
    mgr._bm25_payload = None
    errors: list[Exception] = []

    def run_load() -> None:
        try:
            with patch.object(mgr, "_load_unlocked", return_value=True):
                mgr.load()
        except Exception as exc:
            errors.append(exc)

    def run_search() -> None:
        try:
            for _ in range(5):
                mgr.search_collection(["test"], 1)
        except Exception as exc:
            errors.append(exc)

    threads = [
        threading.Thread(target=run_load),
        threading.Thread(target=run_search),
        threading.Thread(target=run_search),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert not errors


def test_vectorstore_manager_uses_instance_lock() -> None:
    first = VectorStoreManager()
    second = VectorStoreManager()
    assert first._lock is not second._lock
