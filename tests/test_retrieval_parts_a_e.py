"""Retrieval framework parts A–E: contract, scoped search, BM25, rerank, consistency."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.index.types import SearchResult
from local_rag.plugins.errors import PluginContractViolation
from local_rag.retrieval import (
    RetrievalMetadata,
    RetrievalOutcome,
    _rerank_with_fallback,
    _validate_rerank_results,
    execute_retrieval,
)
from local_rag.workspace.scoped_search import ScopedSearchHit, execute_scoped_search


def _mock_ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.config = MagicMock()
    ctx.config.retrieval = MagicMock()
    ctx.config.retrieval.confidence_threshold = 0.45
    ctx.config.retrieval.confidence_margin = 0.05
    ctx.config.retrieval.query_variant_mode = "smart"
    ctx.config.retrieval.rerank_instruction = "test"
    ctx.config.retrieval.rescue_mode = "off"
    ctx.config.retrieval.no_match_forensics_mode = "off"
    ctx.config.retrieval.query_routing_mode = "off"
    ctx.config.retrieval.multi_hop_mode = "off"
    ctx.config.retrieval.multi_hop_max_subqueries = 4
    ctx.config.retrieval.rescue_topn_multiplier = 2
    ctx.config.retrieval.rescue_variant_mode = "smart"
    ctx.config.retrieval.log_no_match_top_k = 5
    ctx.config.retrieval.log_no_match_snippet_chars = 200
    ctx.reranker = MagicMock()
    return ctx


def test_execute_retrieval_empty_query_returns_no_match() -> None:
    with patch("local_rag.retrieval.vectorstore.is_ready", return_value=True, autospec=True):
        outcome = execute_retrieval(query="   ", max_results=3, ctx=_mock_ctx())
    assert outcome.status == "no_match"
    assert "empty" in outcome.message.lower()


def test_bm25_index_loaded_false_when_no_payload() -> None:
    from local_rag.vectorstore import bm25_index_loaded

    store = MagicMock()
    store._bm25_payload = None
    with patch("local_rag.vectorstore.is_ready", return_value=True, autospec=True), patch(
        "local_rag.vectorstore.get_db",
        return_value=store,
        autospec=True,
    ):
        assert bm25_index_loaded() is False


def test_execute_retrieval_sets_bm25_stale_when_chunks_but_no_bm25() -> None:
    status = MagicMock(chunk_count=10)
    expansion = MagicMock(search_variants=["q"], rerank_query="q")
    diag = MagicMock(variant_count=1, variant_failures=0, candidate_count=0)
    ctx = _mock_ctx()
    ctx.reranker.rerank.return_value = []
    with patch("local_rag.retrieval.vectorstore.is_ready", return_value=True, autospec=True), patch(
        "local_rag.retrieval.vectorstore.status",
        return_value=status,
        autospec=True,
    ), patch("local_rag.retrieval.vectorstore.bm25_index_loaded", return_value=False, autospec=True), patch(
        "local_rag.retrieval.vectorstore.expand_query_for_search",
        return_value=expansion,
        autospec=True,
    ), patch(
        "local_rag.retrieval.vectorstore.search_with_diagnostics",
        return_value=([], diag),
        autospec=True,
    ):
        outcome = execute_retrieval(query="policy", max_results=3, ctx=ctx)
    assert outcome.metadata.bm25_stale is True


def test_validate_rerank_results_rejects_non_list() -> None:
    reranker = MagicMock()
    with pytest.raises(PluginContractViolation):
        _validate_rerank_results("not-a-list", reranker)


def test_rerank_fallback_propagates_plugin_contract_violation() -> None:
    reranker = MagicMock()
    reranker.is_ready.return_value = True
    reranker.rerank.return_value = {"bad": "shape"}
    hit = SearchResult(
        document="d",
        source="s.pdf",
        doc_type="PDF",
        page=1,
        vector_score=0.5,
    )
    with pytest.raises(PluginContractViolation):
        _rerank_with_fallback(
            reranker,
            query="q",
            raw_results=[hit],
            top_n=1,
            instruction="",
            rerank_query=None,
        )


def test_rerank_failure_falls_back_to_vector_scores() -> None:
    reranker = MagicMock()
    reranker.is_ready.return_value = True
    reranker.rerank.side_effect = RuntimeError("rerank server unavailable")
    hit = SearchResult(
        document="Support hours are Monday to Friday.",
        source="lumen-handbook.md",
        doc_type="md",
        page=1,
        vector_score=0.034,
    )
    ranked, reranker_used = _rerank_with_fallback(
        reranker,
        query="support hours",
        raw_results=[hit],
        top_n=1,
        instruction="",
        rerank_query=None,
    )
    assert reranker_used is False
    assert ranked[0].rerank_score == 0.034


def test_vector_only_fallback_accepts_rrf_scores_without_reranker() -> None:
    """RRF scores (~0.02) must not fail the cross-encoder confidence gate."""
    from local_rag.retrieval import _resolve_retrieval_status

    reranker = MagicMock()
    reranker.is_ready.return_value = False
    hit = SearchResult(
        document="RFP template section",
        source="template.xlsx",
        doc_type="XLSX",
        page=1,
        vector_score=0.016,
    )
    ranked, reranker_used = _rerank_with_fallback(
        reranker,
        query="RFP sections",
        raw_results=[hit],
        top_n=1,
        instruction="",
        rerank_query=None,
    )
    assert reranker_used is False
    assert ranked
    diagnostics = MagicMock(variant_count=1, variant_failures=0, candidate_count=1)
    ctx = _mock_ctx()
    status, _message = _resolve_retrieval_status(
        ranked,
        diagnostics,
        ctx.config.retrieval.confidence_threshold,
        ctx.config.retrieval,
        reranker_used=reranker_used,
    )
    assert status == "ok"


def test_scoped_search_maps_project_id_from_hit_metadata() -> None:
    hit_a = SearchResult(
        document="a",
        source="a.pdf",
        doc_type="PDF",
        page=1,
        vector_score=0.9,
        rerank_score=0.9,
        project_id="proj-a",
    )
    hit_b = SearchResult(
        document="b",
        source="b.pdf",
        doc_type="PDF",
        page=1,
        vector_score=0.8,
        rerank_score=0.8,
        project_id="proj-b",
    )
    meta = RetrievalMetadata(1, 0, 2, 2, 2, 1.0, 1.0, 2.0, 0.9, False)
    registry = MagicMock()
    registry.is_org_stopped.return_value = False

    def manifest_for(pid: str) -> MagicMock:
        m = MagicMock()
        m.to_dict.return_value = {"project_id": pid, "index": {}}
        return m

    def retrieval_for(*, ctx: object, **_: object) -> RetrievalOutcome:
        pid = getattr(ctx, "manifest", {}).get("project_id", "")
        hit = hit_a if pid == "proj-a" else hit_b
        return RetrievalOutcome(
            status="ok",
            message="ok",
            results=[hit],
            metadata=meta,
        )

    with (
        patch(
            "local_rag.org_registry.get_org_registry",
            return_value=registry,
            autospec=True,
        ),
        patch("local_rag.workspace.scoped_search.filter_project_ids_for_org", return_value=["proj-a", "proj-b"], autospec=True),
        patch("local_rag.workspace.scoped_search._org_id_for_project_ids", return_value="org-1", autospec=True),
        patch("local_rag.workspace.scoped_search.load_manifest", side_effect=manifest_for, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.load", autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.is_ready", return_value=True, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.status", autospec=True) as mock_status,
        patch("local_rag.workspace.scoped_search.execute_retrieval", side_effect=retrieval_for, autospec=True),
        patch(
            "local_rag.workspace.scoped_search.request_manifest_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
            autospec=True,
        ),
        patch(
            "local_rag.workspace.scoped_search.runtime_snapshot_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
            autospec=True,
        ),
        patch(
            "local_rag.workspace.scoped_search.RuntimeSnapshot.from_manifest",
            return_value=MagicMock(),
            autospec=True,
        ),
        patch("local_rag.workspace.scoped_search.RAGContext.for_snapshot", autospec=True) as mock_ctx,
    ):
        mock_ctx.side_effect = lambda _snap, manifest_dict: MagicMock(manifest=manifest_dict)
        mock_status.return_value = MagicMock(chunk_count=5)
        outcome = execute_scoped_search(["proj-a", "proj-b"], query="q", max_results=5)

    assert outcome.status == "ok"
    pids = {h.project_id for h in outcome.hits}
    assert pids == {"proj-a", "proj-b"}


def test_scoped_search_raises_when_projects_span_orgs() -> None:
    def fake_resolve(pid: str) -> tuple[str, str]:
        return ("org-a", "n1") if pid == "p1" else ("org-b", "n2")

    with patch(
        "local_rag.workspace.scoped_search.resolve_project_org_context",
        side_effect=fake_resolve,
        autospec=True,
    ):
        outcome = execute_scoped_search(["p1", "p2"], query="q", max_results=3)
    assert outcome.status == "isolation_error"
    assert outcome.hits == []


def test_scoped_search_runs_retrieval_per_project() -> None:
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "p1", "index": {}}
    retrieval_calls = 0
    registry = MagicMock()
    registry.is_org_stopped.return_value = False

    def capture_retrieval(**_: object) -> RetrievalOutcome:
        nonlocal retrieval_calls
        retrieval_calls += 1
        return RetrievalOutcome(
            status="no_match",
            message="none",
            results=[],
            metadata=RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False),
        )

    with (
        patch(
            "local_rag.org_registry.get_org_registry",
            return_value=registry,
            autospec=True,
        ),
        patch("local_rag.workspace.scoped_search.filter_project_ids_for_org", return_value=["p1", "p2"], autospec=True),
        patch("local_rag.workspace.scoped_search._org_id_for_project_ids", return_value="org-1", autospec=True),
        patch("local_rag.workspace.scoped_search.load_manifest", return_value=manifest, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.load", autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.is_ready", return_value=True, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.status", autospec=True) as mock_status,
        patch("local_rag.workspace.scoped_search.execute_retrieval", side_effect=capture_retrieval, autospec=True),
        patch(
            "local_rag.workspace.scoped_search.request_manifest_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
            autospec=True,
        ),
        patch(
            "local_rag.workspace.scoped_search.runtime_snapshot_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
            autospec=True,
        ),
        patch(
            "local_rag.workspace.scoped_search.RuntimeSnapshot.from_manifest",
            return_value=MagicMock(),
            autospec=True,
        ),
        patch("local_rag.workspace.scoped_search.RAGContext.for_snapshot", return_value=MagicMock(), autospec=True),
    ):
        mock_status.return_value = MagicMock(chunk_count=5)
        execute_scoped_search(["p1", "p2"], query="policy", max_results=3)

    assert retrieval_calls == 2


def test_build_chroma_where_restricts_project_ids() -> None:
    from local_rag.index.chroma_filters import build_chroma_where

    clause = build_chroma_where(project_scope=["alpha", "beta"])
    assert clause is not None
    assert clause == {"project_id": {"$in": ["alpha", "beta"]}}


def test_scoped_search_not_ready_returns_retrieval_error() -> None:
    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "p1", "index": {}}
    registry = MagicMock()
    registry.is_org_stopped.return_value = False
    with (
        patch(
            "local_rag.org_registry.get_org_registry",
            return_value=registry,
            autospec=True,
        ),
        patch("local_rag.workspace.scoped_search.filter_project_ids_for_org", return_value=["p1"], autospec=True),
        patch("local_rag.workspace.scoped_search._org_id_for_project_ids", return_value="org-1", autospec=True),
        patch("local_rag.workspace.scoped_search.load_manifest", return_value=manifest, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.load", autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.is_ready", return_value=False, autospec=True),
        patch(
            "local_rag.workspace.scoped_search.request_manifest_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
            autospec=True,
        ),
        patch(
            "local_rag.workspace.scoped_search.runtime_snapshot_context",
            return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock()),
            autospec=True,
        ),
        patch(
            "local_rag.workspace.scoped_search.RuntimeSnapshot.from_manifest",
            return_value=MagicMock(),
            autospec=True,
        ),
    ):
        outcome = execute_scoped_search(["p1"], query="q", max_results=3)
    assert outcome.status == "retrieval_error"


def test_generation_skips_llm_on_kb_not_ready() -> None:
    import asyncio

    async def _run() -> None:
        from local_rag.generation.pipeline import GenerationPipeline

        pipeline = GenerationPipeline({"project_id": "demo", "generation": {"enabled": True}})
        bad = RetrievalOutcome(
            status="kb_not_ready",
            message="not ready",
            results=[],
            metadata=RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False),
        )
        with (
            patch("local_rag.generation.pipeline.execute_retrieval", return_value=bad, autospec=True),
            patch(
                "local_rag.core.active_context.get_active_context",
                return_value=MagicMock(),
                autospec=True,
            ),
        ):
            result = await pipeline.retrieve_and_generate(question="hi")
        assert "Information not found" in (result.answer or "")
        assert result.generation_ms == 0

    asyncio.run(_run())
