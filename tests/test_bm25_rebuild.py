"""BM25 rebuild uses decryption before tokenization."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture(autouse=True)
def _bm25_dev_mode() -> Generator[None, None, None]:
    with patch.dict(os.environ, {"LOCAL_RAG_DEV_MODE": "1"}, clear=False):
        yield

from local_rag.index.bm25_store import (
    BM25_JSON_NAME,
    load_bm25_payload,
    rebuild_bm25_from_collection,
    _verify_pickle,
)
from local_rag.index.bm25_store import _bm25_paths as bm25_paths


def test_rebuild_decrypts_before_tokenize(tmp_path: Path) -> None:
    collection = MagicMock()
    collection.get.return_value = {
        "documents": ["cipher-text-chunk"],
        "metadatas": [{"source": "a.pdf"}],
        "ids": ["id-1"],
    }
    plain = ["decrypted chunk text"]
    with patch(
        "local_rag.index.bm25_store.decrypt_documents_batch",
        return_value=plain,
    ) as decrypt_mock, patch(
        "local_rag.index.bm25_store.is_db_encryption_enabled",
        return_value=False,
    ), patch(
        "local_rag.index.bm25_store.prepare_storage_batch",
        return_value=(plain, [{"source": "a.pdf"}]),
    ), patch(
        "local_rag.index.bm25_store.tokenize_for_bm25",
        return_value=["decrypted", "chunk"],
    ) as tokenize_mock:
        rebuild_bm25_from_collection(collection, db_path=tmp_path)
    decrypt_mock.assert_called_once()
    tokenize_mock.assert_called_once_with(plain[0])
    pkl_path, json_path, hmac_path = bm25_paths(tmp_path)
    assert pkl_path.is_file()
    assert json_path.is_file()
    assert json_path.name == BM25_JSON_NAME
    assert not json_path.name.endswith(".pkl")
    blob = pkl_path.read_bytes()
    assert _verify_pickle(blob, hmac_path)
    assert load_bm25_payload(tmp_path) is not None


def test_rebuild_skips_json_sidecar_when_encryption_enabled(tmp_path: Path) -> None:
    collection = MagicMock()
    collection.get.return_value = {
        "documents": ["cipher-text"],
        "metadatas": [{}],
        "ids": ["id-1"],
    }
    with patch(
        "local_rag.index.bm25_store.decrypt_documents_batch",
        return_value=["plain"],
    ), patch(
        "local_rag.index.bm25_store.is_db_encryption_enabled",
        return_value=True,
    ), patch(
        "local_rag.index.bm25_store.prepare_storage_batch",
        return_value=(["stored"], [{}]),
    ), patch(
        "local_rag.index.bm25_store.tokenize_for_bm25",
        return_value=["plain"],
    ):
        rebuild_bm25_from_collection(collection, db_path=tmp_path)
    _, json_path, _ = bm25_paths(tmp_path)
    assert not json_path.is_file()
