"""Chroma metadata mapping for ingest chunk payloads."""

from __future__ import annotations

from local_rag.ingest.chunk_meta import chunk_item_to_chroma_meta


def test_chunk_item_to_chroma_meta_includes_parent_fields() -> None:
    meta = chunk_item_to_chroma_meta(
        {
            "page": 1,
            "total": 3,
            "heading": "Security > Encryption",
            "rerank_text": "child",
            "section_id": "sec-1",
            "parent_text": "Full section",
            "content_hash": "abc",
            "ingest_source": "test",
        },
        source="policy.pdf",
        file_type="pdf",
        doc_hash="dh1",
        ingested_at="2026-01-01T00:00:00Z",
        chunk_index=7,
    )
    assert meta["section_id"] == "sec-1"
    assert meta["parent_text"] == "Full section"
    assert meta["chunk_index"] == 7
