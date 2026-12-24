"""purge_org_chroma deletes collections in HTTP mode."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.vectorstore.chroma_client import purge_org_chroma


def test_purge_org_chroma_requires_chroma_host(monkeypatch) -> None:
    monkeypatch.delenv("CHROMA_HOST", raising=False)
    with pytest.raises(RuntimeError, match="CHROMA_HOST is required"):
        purge_org_chroma("test-org")


def test_purge_org_chroma_deletes_listed_collections(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    coll_a = MagicMock()
    coll_a.name = "p1_kb"
    coll_b = MagicMock()
    coll_b.name = "p2_kb"
    client = MagicMock()
    client.list_collections.return_value = [coll_a, coll_b]

    with patch(
        "local_rag.vectorstore.chroma_client.create_chroma_client",
        return_value=client,
    ):
        deleted = purge_org_chroma("test-org")
    assert deleted == ["p1_kb", "p2_kb"]
    assert client.delete_collection.call_count == 2
