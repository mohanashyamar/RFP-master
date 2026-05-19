"""Parent-child ingest metadata and retrieval rollup."""

from __future__ import annotations

from local_rag.index.fusion import result_fusion_key, weighted_reciprocal_rank_fusion
from local_rag.index.parent_child import (
    cap_parent_text,
    make_section_id,
    resolve_context_document,
    search_result_from_stored_hit,
)
from local_rag.index.types import SearchResult


def test_make_section_id_scoped_to_source() -> None:
    id_a = make_section_id("a.pdf", "Same section body.")
    id_b = make_section_id("b.pdf", "Same section body.")
    assert id_a != id_b
    assert make_section_id("a.pdf", "Same section body.") == id_a


def test_cap_parent_text_respects_limit() -> None:
    long_text = "x" * 20_000
    capped = cap_parent_text(long_text)
    assert len(capped) <= 8000


def test_rollup_swaps_document_keeps_child_rerank() -> None:
    hit = search_result_from_stored_hit(
        "[Source: policy.pdf | Section: Security]\nchild chunk body",
        {
            "parent_text": "Full parent section with surrounding context.",
            "rerank_text": "child chunk body",
            "source": "policy.pdf",
            "type": "pdf",
            "page": 2,
            "section_id": "sec-abc",
        },
        chunk_id="chunk_42",
        vector_score=0.91,
    )
    assert hit.document == "Full parent section with surrounding context."
    assert hit.rerank_text == "child chunk body"
    assert hit.section_id == "sec-abc"
    assert hit.chunk_id == "chunk_42"


def test_resolve_context_document_without_parent() -> None:
    stored = "[Source: f.pdf]\nonly child"
    assert resolve_context_document(stored, {}) == stored


def test_fusion_dedupes_same_section_id() -> None:
    section = "section-1"
    dense = SearchResult(
        document="Parent section text.",
        source="doc.pdf",
        doc_type="PDF",
        page=1,
        vector_score=0.8,
        rerank_text="child one",
        chunk_id="chunk_1",
        section_id=section,
    )
    sparse = SearchResult(
        document="Parent section text.",
        source="doc.pdf",
        doc_type="PDF",
        page=1,
        vector_score=0.7,
        rerank_text="child two",
        chunk_id="chunk_2",
        section_id=section,
    )
    assert result_fusion_key(dense) == result_fusion_key(sparse)
    fused = weighted_reciprocal_rank_fusion(
        [dense],
        [sparse],
        k=60,
        weight_dense=1.0,
        weight_sparse=1.0,
    )
    assert len(fused) == 1
