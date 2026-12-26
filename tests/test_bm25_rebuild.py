"""BM25 rebuild uses decryption before tokenization."""

from __future__ import annotations

import json
import os
from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from rank_bm25 import BM25Okapi


@pytest.fixture(autouse=True)
def _bm25_dev_mode() -> Generator[None, None, None]:
    with patch.dict(os.environ, {"SMARTD_DEPLOY_PROFILE": "dev-docker"}, clear=False):
        yield

from local_rag.index.bm25_store import (
    BM25_JSON_NAME,
    load_bm25_payload,
    rebuild_bm25_from_collection,
    search_bm25_payload,
    _sign_bytes,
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
        autospec=True,
    ) as decrypt_mock, patch(
        "local_rag.index.bm25_store.is_db_encryption_enabled",
        return_value=False,
        autospec=True,
    ), patch(
        "local_rag.index.bm25_store.prepare_storage_batch",
        return_value=(plain, [{"source": "a.pdf"}]),
        autospec=True,
    ), patch(
        "local_rag.index.bm25_store.tokenize_for_bm25",
        return_value=["decrypted", "chunk"],
        autospec=True,
    ) as tokenize_mock:
        rebuild_bm25_from_collection(collection, db_path=tmp_path)
    decrypt_mock.assert_called_once()
    tokenize_mock.assert_called_once_with(plain[0])
    json_path, hmac_path = bm25_paths(tmp_path)
    assert json_path.is_file()
    assert json_path.name == BM25_JSON_NAME
    assert not hmac_path.is_file()
    raw_text = json_path.read_text(encoding="utf-8")
    payload = json.loads(raw_text)
    inner = {key: value for key, value in payload.items() if key != "hmac"}
    inner_text = json.dumps(inner, ensure_ascii=False, sort_keys=True)
    assert payload["hmac"] == _sign_bytes(inner_text.encode("utf-8"))
    assert load_bm25_payload(tmp_path) is not None


def test_rebuild_writes_signed_json_when_encryption_enabled(tmp_path: Path) -> None:
    collection = MagicMock()
    collection.get.return_value = {
        "documents": ["cipher-text"],
        "metadatas": [{}],
        "ids": ["id-1"],
    }
    with patch(
        "local_rag.index.bm25_store.decrypt_documents_batch",
        return_value=["plain"],
        autospec=True,
    ), patch(
        "local_rag.index.bm25_store.is_db_encryption_enabled",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.index.bm25_store.prepare_storage_batch",
        return_value=(["stored"], [{}]),
        autospec=True,
    ), patch(
        "local_rag.index.bm25_store.tokenize_for_bm25",
        return_value=["plain"],
        autospec=True,
    ):
        rebuild_bm25_from_collection(collection, db_path=tmp_path)
    json_path, hmac_path = bm25_paths(tmp_path)
    assert json_path.is_file()
    assert not hmac_path.is_file()
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload.get("tokenized") == []
    assert payload.get("tokenized_enc")
    assert payload.get("hmac")


def test_search_bm25_payload_applies_where_filters() -> None:
    docs = ["sales contract", "legal policy", "sales pipeline"]
    payload = {
        "index": BM25Okapi([["sales", "contract"], ["legal", "policy"], ["sales", "pipeline"]]),
        "documents": docs,
        "metadatas": [
            {"project_id": "proj-sales", "org_id": "org-a"},
            {"project_id": "proj-legal", "org_id": "org-a"},
            {"project_id": "proj-sales", "org_id": "org-a"},
        ],
        "ids": ["a", "b", "c"],
    }
    results = search_bm25_payload(
        payload,
        query="sales",
        n_results=5,
        where={"$and": [{"org_id": {"$eq": "org-a"}}, {"project_id": {"$eq": "proj-sales"}}]},
    )
    assert results
    assert all(item.project_id == "proj-sales" for item in results)


def test_search_bm25_payload_excludes_cross_org_chunks() -> None:
    docs = ["sales contract", "legal policy", "sales pipeline"]
    payload = {
        "index": BM25Okapi([["sales", "contract"], ["legal", "policy"], ["sales", "pipeline"]]),
        "documents": docs,
        "metadatas": [
            {"project_id": "proj-a", "org_id": "org-a"},
            {"project_id": "proj-legal", "org_id": "org-b"},
            {"project_id": "proj-a", "org_id": "org-a"},
        ],
        "ids": ["a", "b", "c"],
    }
    org_a_results = search_bm25_payload(
        payload,
        query="sales",
        n_results=5,
        where={"org_id": {"$eq": "org-a"}},
    )
    assert org_a_results
    assert all(item.project_id == "proj-a" for item in org_a_results)
    org_b_results = search_bm25_payload(
        payload,
        query="legal",
        n_results=5,
        where={"org_id": {"$eq": "org-b"}},
    )
    assert len(org_b_results) == 1
    assert org_b_results[0].project_id == "proj-legal"
