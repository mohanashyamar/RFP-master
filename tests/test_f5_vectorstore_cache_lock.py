"""get_db() uses a lock around _manager_cache."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag import vectorstore


def test_get_db_acquires_manager_cache_lock() -> None:
    mock_lock = MagicMock()
    with patch.object(vectorstore, "_manager_cache_lock", mock_lock), patch.object(
        vectorstore,
        "_snapshot_cache_key",
        return_value="snap-key",
    ), patch.object(vectorstore, "_manager_cache", {}), patch.object(
        vectorstore,
        "VectorStoreManager",
        return_value=MagicMock(),
    ):
        vectorstore.get_db()
    mock_lock.__enter__.assert_called()
