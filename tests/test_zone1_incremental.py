"""Zone 1: incremental ingest, corpus tags, chroma filters, Excel headers."""

from __future__ import annotations

import os

import pytest
from unittest.mock import MagicMock

import pandas as pd

from local_rag.index.chroma_filters import build_chroma_where
from local_rag.ingest.corpus_tags import load_corpus_tags, merge_corpus_tags_into_meta
from local_rag.ingest.incremental import apply_incremental_ingest
from local_rag.ingest.parse_files import _apply_true_header_row, _find_true_header_row_index


@pytest.fixture(autouse=True)
def _incremental_ingest_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "local_rag.ingest.chunk_meta.scope_fields_for_active_project",
        lambda: {"org_id": "org-test", "project_id": "proj-test"},
    )
    monkeypatch.setattr(
        "local_rag.security.document_acl.acl_fields_for_ingest",
        lambda: {"access_mode": "open"},
    )
    monkeypatch.setattr(
        "local_rag.ingest.incremental._resolve_dense_store",
        lambda _collection, _embedding_fn: None,
    )


def test_load_corpus_tags_from_env(monkeypatch) -> None:
    monkeypatch.setenv(
        "INGEST_CORPUS_TAGS",
        '{"team": "infosec", "doc_year": "2024", "ignored": "x"}',
    )
    tags = load_corpus_tags()
    assert tags == {"team": "infosec", "doc_year": "2024"}


def test_merge_corpus_tags_into_meta() -> None:
    row: dict = {"source": "a.pdf"}
    merge_corpus_tags_into_meta(row, {"team": "legal", "doc_year": "2023"})
    assert row["team"] == "legal"
    assert row["doc_year"] == "2023"


def test_build_chroma_where_combines_tags() -> None:
    clause = build_chroma_where(
        filter_source="policy.pdf",
        filter_team="infosec",
        filter_doc_year="2024",
    )
    assert clause is not None
    assert "$and" in clause


def test_find_true_header_row_skips_boilerplate() -> None:
    df = pd.DataFrame([
        ["Please complete all fields below.", "", ""],
        ["Legal notice — confidential.", "", ""],
        ["Requirement", "Response", "Evidence"],
        ["Encryption at rest", "AES-256", "SOC2"],
    ])
    idx = _find_true_header_row_index(df)
    assert idx == 2


def test_apply_true_header_row_promotes_row_three() -> None:
    df = pd.DataFrame([
        ["Instructions", "", ""],
        ["Question", "Answer", "Notes"],
        ["Q1", "Yes", "Doc A"],
    ])
    normalized = _apply_true_header_row(df)
    assert list(normalized.columns) == ["Question", "Answer", "Notes"]
    assert len(normalized) == 1
    assert normalized.iloc[0]["Question"] == "Q1"


def test_incremental_adds_and_deletes_stale_chunks() -> None:
    collection = MagicMock()
    collection.get.return_value = {
        "ids": ["chunk_0", "chunk_1"],
        "metadatas": [
            {"content_hash": "hash_keep", "source": "doc.txt"},
            {"content_hash": "hash_remove", "source": "doc.txt"},
        ],
    }
    collection.count.return_value = 0

    added_batches: list[int] = []

    def batch_add(coll, embed, ids, docs, metas) -> None:
        added_batches.append(len(docs))

    filepath = MagicMock()
    filepath.name = "doc.txt"
    filepath.suffix = ".txt"

    parsed = [
        {
            "embed_text": "kept chunk",
            "content_hash": "hash_keep",
            "page": 1,
            "total": 1,
            "heading": "",
        },
        {
            "embed_text": "new chunk",
            "content_hash": "hash_new",
            "page": 1,
            "total": 1,
            "heading": "",
        },
    ]

    added, deleted, _unchanged, _new_ids, _removed_ids, _errors = apply_incremental_ingest(
        collection,
        MagicMock(),
        filepath,
        parsed,
        doc_hash="abc",
        ingested_at="2026-01-01T00:00:00Z",
        batch_add=batch_add,
    )

    assert deleted == 1
    assert added == 1
    assert _errors == []
    collection.delete.assert_called_once()
    assert added_batches == [1]


def test_incremental_add_failure_rolls_back_new_chunks() -> None:
    collection = MagicMock()
    collection.get.return_value = {"ids": [], "metadatas": []}

    def batch_add_fail(_coll, _embed, _ids, _docs, _metas) -> None:
        raise RuntimeError("embed failed")

    filepath = MagicMock()
    filepath.name = "doc.txt"
    filepath.suffix = ".txt"

    parsed = [
        {
            "embed_text": "new chunk",
            "content_hash": "hash_new",
            "page": 1,
            "total": 1,
            "heading": "",
        },
    ]

    with pytest.raises(RuntimeError, match="embed failed"):
        apply_incremental_ingest(
            collection,
            MagicMock(),
            filepath,
            parsed,
            doc_hash="abc",
            ingested_at="2026-01-01T00:00:00Z",
            batch_add=batch_add_fail,
        )
    collection.delete.assert_called()
