"""Multi-tenant isolation tests for QdrantDenseStore."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.index.dense.qdrant_store import QdrantDenseStore
from local_rag.org.isolation import OrgIsolationError


def _make_store() -> QdrantDenseStore:
    return QdrantDenseStore(
        url="http://localhost:6333",
        collection="shared_kb",
        embedding_model="test-model",
    )


def test_count_uses_org_filter():
    pytest.importorskip("qdrant_client")
    store = _make_store()
    mock_client = MagicMock()
    mock_client.count.return_value = MagicMock(count=7)
    with patch.object(store, "_client_instance", return_value=mock_client):
        count = store.count(org_id="org-a")
    assert count == 7
    kwargs = mock_client.count.call_args.kwargs
    assert kwargs["collection_name"] == "shared_kb"
    assert kwargs["count_filter"] is not None


def test_iter_all_chunks_uses_org_scroll_filter():
    pytest.importorskip("qdrant_client")
    store = _make_store()
    mock_client = MagicMock()
    mock_client.scroll.return_value = ([], None)
    with patch.object(store, "_client_instance", return_value=mock_client):
        list(store.iter_all_chunks(org_id="org-a", batch_size=10))
    kwargs = mock_client.scroll.call_args.kwargs
    assert kwargs["scroll_filter"] is not None


def test_delete_by_source_scopes_org_id():
    pytest.importorskip("qdrant_client")
    store = _make_store()
    mock_client = MagicMock()
    mock_client.count.side_effect = [MagicMock(count=3), MagicMock(count=1)]
    with patch.object(store, "_client_instance", return_value=mock_client):
        deleted = store.delete_by_source("report.pdf", org_id="org-a")
    assert deleted == 2
    delete_kwargs = mock_client.delete.call_args.kwargs
    filt = delete_kwargs["points_selector"].filter
    keys = [c.key for c in filt.must]
    assert "org_id" in keys
    assert "source" in keys


def test_delete_by_source_rejects_blank_org_id():
    store = _make_store()
    with pytest.raises(OrgIsolationError):
        store.delete_by_source("report.pdf", org_id="")


def test_build_qdrant_client_passes_api_key():
    pytest.importorskip("qdrant_client")
    from local_rag.index.dense.qdrant_client_helpers import build_qdrant_client

    with patch.dict("os.environ", {"QDRANT_API_KEY": "secret-key"}, clear=False):
        with patch("qdrant_client.QdrantClient") as client_cls:
            build_qdrant_client(url="http://localhost:6333")
    client_cls.assert_called_once()
    assert client_cls.call_args.kwargs.get("api_key") == "secret-key"
