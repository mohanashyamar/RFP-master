"""Multi-tenant isolation tests for ChromaDenseStore."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.index.dense.chroma_store import ChromaDenseStore
from local_rag.org.isolation import OrgIsolationError


def _make_store() -> ChromaDenseStore:
    return ChromaDenseStore(
        collection=MagicMock(),
        embed_query=lambda texts: [[0.1, 0.2]],
    )


def test_count_uses_org_filter():
    store = _make_store()
    mock_collection = store._collection
    mock_collection.count.return_value = 4
    count = store.count(org_id="org-a")
    assert count == 4
    assert mock_collection.count.call_args.kwargs["where"] is not None


def test_query_by_text_merges_org_filter():
    store = _make_store()
    mock_collection = store._collection
    mock_collection.query.return_value = {
        "documents": [[]],
        "metadatas": [[]],
        "distances": [[]],
        "ids": [[]],
    }
    store.query_by_text("hello", top_k=3, org_id="org-a")
    assert mock_collection.query.call_args.kwargs["where"] is not None


def test_delete_by_source_rejects_blank_org_id():
    store = _make_store()
    with pytest.raises(OrgIsolationError):
        store.delete_by_source("report.pdf", org_id="")


def test_delete_by_ids_scopes_to_org_metadata():
    store = _make_store()
    mock_collection = store._collection
    mock_collection.get.return_value = {
        "ids": ["c1", "c2"],
        "metadatas": [{"org_id": "org-a"}, {"org_id": "org-b"}],
    }
    store.delete_by_ids(["c1", "c2"], org_id="org-a")
    mock_collection.delete.assert_called_once_with(ids=["c1"])
