"""Index operations facade delegates to VectorStoreManager public API."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.index import operations


def test_delete_chunks_by_source_delegates() -> None:
    mock_mgr = MagicMock()
    mock_mgr.is_ready.return_value = True
    mock_mgr.delete_by_source.return_value = 3
    with patch("local_rag.index.operations.get_db", return_value=mock_mgr), patch(
        "local_rag.index.operations.bump_kb_revision_marker",
    ), patch(
        "local_rag.index.registry.resolve_backend_name",
        return_value="chroma",
    ):
        deleted = operations.delete_chunks_by_source("doc.pdf")
    mock_mgr.delete_by_source.assert_called_once_with("doc.pdf")
    mock_mgr.rebuild_bm25_sidecar.assert_called_once()
    assert deleted == 3


def test_reset_store_binding_delegates() -> None:
    mock_mgr = MagicMock()
    with patch("local_rag.index.operations.get_db", return_value=mock_mgr):
        operations.reset_store_binding()
    mock_mgr.reset_binding.assert_called_once()


def test_index_operations_exports() -> None:
    assert callable(operations.get_chunk_count)
    assert callable(operations.delete_chunks_by_source)
    assert callable(operations.reset_store_binding)
    assert callable(operations.reload_store)
    assert callable(operations.rebuild_sparse_index)
