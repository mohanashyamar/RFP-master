"""get_db() uses a lock around _manager_cache."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag import vectorstore
from local_rag.vectorstore import cache as cache_mod


def test_get_db_acquires_manager_cache_lock() -> None:
    mock_lock = MagicMock()
    with patch.object(cache_mod, "_manager_cache_lock", mock_lock), patch.object(
        cache_mod,
        "_snapshot_cache_key",
        return_value="snap-key",
    ), patch.object(cache_mod, "_manager_cache", {}), patch.object(
        vectorstore,
        "VectorStoreManager",
        return_value=MagicMock(),
    ):
        vectorstore.get_db()
    mock_lock.__enter__.assert_called()


def test_snapshot_cache_key_requires_snapshot_with_request_manifest() -> None:
    with patch(
        "local_rag.runtime_config.snapshot.get_scoped_request_snapshot",
        return_value=None,
    ), patch(
        "local_rag.runtime_config.state.get_request_manifest",
        return_value=object(),
    ):
        try:
            cache_mod._snapshot_cache_key()
        except RuntimeError as exc:
            assert "runtime snapshot" in str(exc).lower()
        else:
            raise AssertionError("Expected RuntimeError for missing runtime snapshot scope")
