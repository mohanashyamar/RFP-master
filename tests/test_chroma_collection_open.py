"""Chroma collection open helpers (embedding-fn conflict, already exists)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import chromadb
import pytest

from local_rag.vectorstore.chroma_load import (
    create_collection_or_open,
    open_existing_collection,
    open_or_create_collection,
)


def test_open_existing_collection_retries_without_embedding_fn_on_value_error() -> None:
    client = MagicMock()
    collection = MagicMock()
    embed_fn = MagicMock()
    client.get_collection.side_effect = [
        ValueError("embedding function conflict"),
        collection,
    ]
    result = open_existing_collection(client, "kb", embed_fn)
    assert result is collection
    assert client.get_collection.call_count == 2
    client.get_collection.assert_any_call(name="kb", embedding_function=embed_fn)
    client.get_collection.assert_any_call(name="kb")


@pytest.mark.parametrize(
    "create_error",
    [
        chromadb.errors.InternalError("Collection [kb] already exists"),
        chromadb.errors.ChromaError("Collection [kb] already exists"),
    ],
)
def test_create_collection_or_open_on_already_exists(create_error: BaseException) -> None:
    client = MagicMock()
    collection = MagicMock()
    embed_fn = MagicMock()
    client.create_collection.side_effect = create_error
    with patch(
        "local_rag.vectorstore.chroma_load.open_existing_collection",
        return_value=collection,
    ) as open_mock:
        result = create_collection_or_open(client, "kb", embedding_fn=embed_fn)
    assert result is collection
    open_mock.assert_called_once_with(client, "kb", embed_fn)


def test_open_or_create_collection_does_not_recreate_on_embedding_conflict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = MagicMock()
    collection = MagicMock()
    collection.count.return_value = 3
    embed_fn = MagicMock()
    monkeypatch.setattr(
        "local_rag.vectorstore.chroma_load.config.active_collection_name",
        lambda: "company_1_kb",
    )
    with patch(
        "local_rag.vectorstore.chroma_load.open_existing_collection",
        return_value=collection,
    ) as open_mock:
        result = open_or_create_collection(client, embed_fn)
    assert result is collection
    open_mock.assert_called_once_with(client, "company_1_kb", embed_fn)
    client.create_collection.assert_not_called()
