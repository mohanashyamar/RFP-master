"""Tests for N-way RRF fusion."""

from __future__ import annotations

from local_rag.index.fusion import weighted_rrf_fusion_multi
from local_rag.index.types import SearchResult


def _hit(chunk_id: str, score: float = 0.0) -> SearchResult:
    return SearchResult(
        document=f"doc-{chunk_id}",
        source="s",
        doc_type="TXT",
        page=1,
        vector_score=score,
        chunk_id=chunk_id,
    )


def test_weighted_rrf_fusion_multi_promotes_overlap() -> None:
    list_a = [_hit("a"), _hit("b")]
    list_b = [_hit("b"), _hit("c")]
    fused = weighted_rrf_fusion_multi([(list_a, 1.0), (list_b, 1.0)], k=60)
    assert fused[0].chunk_id == "b"
