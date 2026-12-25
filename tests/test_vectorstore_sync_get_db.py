"""KB sync uses get_db() not deprecated db proxy."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag import vectorstore


def test_sync_vectorstore_calls_get_db_load(monkeypatch) -> None:
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", "chroma")
    monkeypatch.setattr(
        "local_rag.index.registry.resolve_backend_name",
        lambda _index=None: "chroma",
    )
    mock_mgr = MagicMock()
    mock_mgr.load.return_value = True
    with patch("local_rag.vectorstore.revision.read_kb_revision_marker", return_value="rev-2"), patch(
        "local_rag.vectorstore.revision.last_synced_kb_revision",
        return_value="rev-1",
    ), patch("local_rag.vectorstore.cache.get_db", return_value=mock_mgr) as get_db_mock:
        ok = vectorstore.sync_vectorstore_if_kb_rebuilt_externally()
    assert ok is True
    get_db_mock.assert_called_once()
    mock_mgr.load.assert_called_once_with(force=True)
