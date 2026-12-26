"""Schema translation across Chroma, pgvector, Qdrant, and BM25."""

from __future__ import annotations

import pytest

from local_rag.index.bm25_store import _metadata_matches_where
from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.dense.qdrant_client_helpers import (
    chunk_id_from_qdrant_payload,
    qdrant_point_id,
)
from local_rag.index.filters import build_index_filter
from local_rag.index.filters_chroma import translate_index_filter_to_chroma
from local_rag.index.filters_pgvector import translate_index_filter_to_sql
from local_rag.ingest.incremental import deterministic_chunk_id


def test_absent_in_filter_is_contains_on_every_backend() -> None:
    ast = build_index_filter(filter_absent_in="Vendor B")
    assert ast == {"absent_in": {"$contains": "Vendor B"}}
    assert translate_index_filter_to_chroma(ast) == ast

    sql, params = translate_index_filter_to_sql(ast)
    assert "jsonb_typeof" in sql
    assert "string_to_array" in sql
    assert "Vendor B" in params

    assert _metadata_matches_where({"absent_in": ["Vendor B", "Vendor C"]}, ast) is True
    assert _metadata_matches_where({"absent_in": "Vendor B, Vendor C"}, ast) is True
    assert _metadata_matches_where({"absent_in": ["Vendor A"]}, ast) is False
    assert _metadata_matches_where({"absent_in": ["Vendor B extra"]}, ast) is False


def test_qdrant_contains_uses_match_value_not_text_index() -> None:
    pytest.importorskip("qdrant_client")
    from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant

    ast = build_index_filter(filter_absent_in="Vendor B")
    q_filter = translate_index_filter_to_qdrant(ast)
    condition = q_filter.must[0]
    assert condition.key == "absent_in"
    assert condition.match.value == "Vendor B"


def test_unknown_filter_operator_fails_closed() -> None:
    ast = {"source": {"$regex": "secret"}}
    sql, _params = translate_index_filter_to_sql(ast)
    assert sql == "FALSE"
    assert _metadata_matches_where({"source": "secret.pdf"}, ast) is False

    pytest.importorskip("qdrant_client")
    from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant

    with pytest.raises(ValueError, match="Unsupported filter operator"):
        translate_index_filter_to_qdrant(ast)
    with pytest.raises(ValueError, match="Unsupported filter predicate"):
        translate_index_filter_to_qdrant({"source": "doc.pdf"})


def test_coerce_keeps_scalar_lists_for_contains() -> None:
    row = coerce_metadata_row({"absent_in": ["Vendor B", "Vendor C"], "page": 2})
    assert row["absent_in"] == ["Vendor B", "Vendor C"]
    assert row["page"] == 2


def test_qdrant_point_id_round_trips_chunk_prefix() -> None:
    chunk_id = deterministic_chunk_id("doc.pdf", "abc", 0, org_id="org-a")
    point_id = qdrant_point_id(chunk_id)
    assert point_id != chunk_id
    assert qdrant_point_id(chunk_id) == point_id
    assert chunk_id_from_qdrant_payload(point_id, {"chunk_id": chunk_id}) == chunk_id


def test_chroma_contains_matches_list_metadata_not_comma_string() -> None:
    import chromadb
    from chromadb.config import Settings

    client = chromadb.Client(Settings(anonymized_telemetry=False, is_persistent=False))
    collection = client.create_collection("schema_translation_probe")
    collection.add(
        ids=["list-row", "string-row"],
        documents=["list", "string"],
        metadatas=[
            {"absent_in": ["Vendor B", "Vendor C"], "type": "pdf"},
            {"absent_in": "Vendor B, Vendor C", "type": "pdf"},
        ],
    )
    matched = collection.get(where={"absent_in": {"$contains": "Vendor B"}})
    assert matched["ids"] == ["list-row"]


def test_pgvector_type_equality_is_case_insensitive() -> None:
    sql, params = translate_index_filter_to_sql({"type": {"$eq": "PDF"}})
    assert "lower(" in sql
    assert params == ["type", "pdf"]


def test_pgvector_in_operands_are_text() -> None:
    sql, params = translate_index_filter_to_sql({"page": {"$in": [1, 2]}})
    assert "metadata->>" in sql
    assert params == ["page", "1", "2"]


def test_tabular_absent_in_list_survives_chunk_metadata() -> None:
    from local_rag.ingest.chunk_meta import chunk_item_to_index_meta
    from local_rag.ingest.chunking_helpers_meta import tabular_meta_fields

    fields = tabular_meta_fields({
        "chunk_kind": "row",
        "sheet_name": "Security",
        "absent_in": ["Vendor B", "Vendor C"],
    })
    assert fields["absent_in"] == ["Vendor B", "Vendor C"]
    meta = coerce_metadata_row({"type": "XLSX".lower(), **fields})
    assert meta["absent_in"] == ["Vendor B", "Vendor C"]
    assert meta["type"] == "xlsx"
