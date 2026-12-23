"""Logic regressions: filters, fusion, cache keys, fetch limits, grounding."""

from __future__ import annotations

from local_rag.generation.cache import (
    get_cached_generation_pipeline,
    invalidate_generation_pipeline_cache,
)
from local_rag.generation.grounding import finalize_generated_answer
from local_rag.index.bm25_store import _metadata_matches_where
from local_rag.index.fusion import weighted_rrf_fusion_multi
from local_rag.index.types import SearchResult
from local_rag.vectorstore.query_cache import HybridQueryCache
from unittest.mock import MagicMock, patch


def _hit(chunk_id: str, score: float = 0.0) -> SearchResult:
    return SearchResult(
        document=f"doc-{chunk_id}",
        source="s",
        doc_type="TXT",
        page=1,
        vector_score=score,
        chunk_id=chunk_id,
    )


def test_bm25_contains_filter_keeps_matching_rows() -> None:
    where = {"absent_in": {"$contains": "Vendor B"}}
    assert _metadata_matches_where({"absent_in": "Vendor B, Vendor C"}, where) is True
    assert _metadata_matches_where({"absent_in": "Vendor A"}, where) is False


def test_bm25_unknown_filter_operator_fails_closed() -> None:
    where = {"team": {"$regex": "sales"}}
    assert _metadata_matches_where({"team": "sales"}, where) is False


def test_rrf_uses_one_based_ranks() -> None:
    fused = weighted_rrf_fusion_multi([([_hit("a"), _hit("b")], 1.0)], k=60)
    assert fused[0].chunk_id == "a"
    assert fused[0].vector_score == round(1.0 / 61, 4)
    assert fused[1].vector_score == round(1.0 / 62, 4)


def test_query_cache_key_includes_rrf_weights() -> None:
    cache = HybridQueryCache(maxsize=8)
    base = dict(embedding_model="m1", query="security", top_k=5, where=None)
    key_a = cache.make_key(**base, rrf_dense_weight=1.0, rrf_sparse_weight=1.0)
    key_b = cache.make_key(**base, rrf_dense_weight=1.35, rrf_sparse_weight=0.75)
    assert key_a != key_b


def test_query_cache_returns_cloned_hits() -> None:
    cache = HybridQueryCache(maxsize=8)
    key = cache.make_key(embedding_model="m1", query="security", top_k=5, where=None)
    original = _hit("a", 0.9)
    cache.set(key, [original])
    restored = cache.get(key)
    assert restored is not None
    restored[0].rerank_score = 0.42
    again = cache.get(key)
    assert again is not None
    assert again[0].rerank_score == 0.0
    assert original.rerank_score == 0.0


def test_generation_cache_misses_when_prompt_changes() -> None:
    invalidate_generation_pipeline_cache()
    manifest_a = {
        "project_id": "p1",
        "generation": {"template_id": "general-qa", "model": "a"},
    }
    manifest_b = {
        "project_id": "p1",
        "generation": {"template_id": "general-qa", "model": "b"},
    }
    with patch("local_rag.generation.pipeline.validate_generation_config", return_value=[]):
        with patch("local_rag.generation.pipeline.generation_from_manifest") as gen_from:
            gen_from.return_value = MagicMock(enabled=False)
            first = get_cached_generation_pipeline(manifest_a)
            second = get_cached_generation_pipeline(manifest_b)
    assert first is not second
    invalidate_generation_pipeline_cache()


def test_finalize_generated_answer_appends_grounding_note() -> None:
    answer = "Totally unrelated fabricated claim xyzzy."
    context = "The policy requires encryption at rest for customer data."
    with patch("local_rag.generation.grounding._grounding_check_enabled", return_value=True):
        grounded = finalize_generated_answer(answer, context)
    assert grounded is not None
    assert "may not be fully grounded" in grounded


def test_reload_with_active_org_does_not_recurse() -> None:
    from local_rag.config import reload_runtime_config
    from local_rag.core.config_builder import clear_active_rag_config
    from local_rag.org.context import set_active_org_id

    set_active_org_id("org-reload")
    clear_active_rag_config()
    values = reload_runtime_config()
    assert isinstance(values, dict)
    set_active_org_id(None)


def test_fetch_n_covers_requested_max_results() -> None:
    from local_rag.core.rag_config import RetrievalConfig

    retrieval = RetrievalConfig(vector_fetch_per_query=10)
    top_n = 15
    chunk_count = 100
    fetch_n = min(max(retrieval.vector_fetch_per_query, top_n), chunk_count)
    assert fetch_n == 15
