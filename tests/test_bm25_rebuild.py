"""BM25 rebuild uses decryption before tokenization."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.index.bm25_store import rebuild_bm25_from_collection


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
    assert (tmp_path / "bm25_index.pkl").is_file()
