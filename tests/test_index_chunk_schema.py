"""Tests for canonical chunk metadata schema and index filters."""

from __future__ import annotations

import pytest

from local_rag.index.chunk_schema import (
    ALLOWED_META_KEYS,
    REQUIRED_META_KEYS,
    coerce_metadata_row,
    validate_index_metadata,
)
from local_rag.index.filters import build_index_filter
from local_rag.index.filters_pgvector import translate_index_filter_to_sql
from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant


def test_coerce_metadata_row_strips_none_and_stringifies() -> None:
    row = coerce_metadata_row({
        "source": "doc.pdf",
        "page": 1,
        "team": None,
        "tags": ["a", "b"],
    })
    assert row["source"] == "doc.pdf"
    assert row["page"] == 1
    assert "team" not in row
    assert row["tags"] == "['a', 'b']"


def test_validate_index_metadata_requires_core_keys() -> None:
    errors = validate_index_metadata({"source": "x.pdf"})
    assert any("doc_hash" in message for message in errors)


def test_allowed_meta_keys_include_acl_and_pii() -> None:
    assert "access_mode" in ALLOWED_META_KEYS
    assert "pii_detected" in ALLOWED_META_KEYS
    assert "source" in REQUIRED_META_KEYS


def test_build_index_filter_and_pgvector_sql() -> None:
    ast = build_index_filter(org_id="org-1", project_id="rfp", filter_team="legal")
    sql, params = translate_index_filter_to_sql(ast)
    assert "metadata->>" in sql
    assert "org_id" in sql
    assert "org-1" in params
    assert "rfp" in params
    assert "legal" in params


def test_build_index_filter_qdrant_translation() -> None:
    pytest.importorskip("qdrant_client")
    ast = build_index_filter(project_ids=["a", "b"], filter_source="doc.pdf")
    q_filter = translate_index_filter_to_qdrant(ast)
    assert q_filter is not None
