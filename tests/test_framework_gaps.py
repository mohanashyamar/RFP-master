"""Tests for framework gaps verified against FRAMEWORK_REQUIREMENTS.md."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.generation.pipeline import GenerationPipeline
from local_rag.ingest.errors import DimensionMismatch, IngestBusy
from local_rag.ingest.running_registry import mark_ingest_finished, mark_ingest_started
from local_rag.org.isolation import OrgIsolationError, assert_node_in_org
from local_rag.plugins.errors import DuplicatePluginError
from local_rag.plugins.registry import clear_registries_for_tests, register_parser_class
from local_rag.project.errors import ManifestVersionTooNew
from local_rag.project.migrate import migrate_manifest
from local_rag.retrieval import _rerank_with_fallback
from local_rag.workspace.scoped_search import execute_scoped_search


def test_migrate_manifest_raises_version_too_new() -> None:
    with pytest.raises(ManifestVersionTooNew):
        migrate_manifest({"schema_version": 99})


def test_mark_ingest_started_raises_ingest_busy() -> None:
    mark_ingest_finished("busy-proj")
    mark_ingest_started("busy-proj")
    try:
        with pytest.raises(IngestBusy):
            mark_ingest_started("busy-proj")
    finally:
        mark_ingest_finished("busy-proj")


def test_duplicate_plugin_registration() -> None:
    clear_registries_for_tests()

    class ParserA:
        pass

    class ParserB:
        pass

    register_parser_class(".gaptest", cls=ParserA)
    with pytest.raises(DuplicatePluginError):
        register_parser_class(".gaptest", cls=ParserB)
    clear_registries_for_tests()


def test_rerank_fallback_when_not_ready() -> None:
    reranker = MagicMock()
    reranker.is_ready.return_value = False
    hit = MagicMock(vector_score=0.9, rerank_score=0.0)
    hit2 = MagicMock(vector_score=0.1, rerank_score=0.0)
    ranked, reranker_used = _rerank_with_fallback(
        reranker,
        query="q",
        raw_results=[hit2, hit],
        top_n=1,
        instruction="",
        rerank_query=None,
    )
    assert reranker_used is False
    assert len(ranked) == 1
    assert ranked[0].rerank_score == 0.9
    reranker.rerank.assert_not_called()


def test_execute_scoped_search_scope_not_found() -> None:
    outcome = execute_scoped_search(
        [],
        query="x",
        max_results=3,
        scope_node_id="missing-node-id",
    )
    assert outcome.status == "scope_not_found"


def test_generation_llm_failure_returns_structured_answer() -> None:
    import asyncio

    async def _run() -> None:
        pipeline = GenerationPipeline({"project_id": "demo", "generation": {"enabled": True}})
        hit = MagicMock(document="doc", source="s.pdf", rerank_score=0.5, vector_score=0.5)
        ok_outcome = MagicMock(status="ok", results=[hit])
        with patch("local_rag.generation.pipeline.execute_retrieval", return_value=ok_outcome):
            with patch("local_rag.generation.pipeline.llm.generate_async", side_effect=RuntimeError("down")):
                result = await pipeline.retrieve_and_generate(question="hi")
        assert result.answer is not None
        assert "Generation failed" in result.answer

    asyncio.run(_run())


def test_dimension_mismatch_from_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.ingest import dimension_guard

    collection = MagicMock()
    collection.count.return_value = 1
    monkeypatch.setattr(
        dimension_guard,
        "validate_stored_dimensions",
        lambda *_a, **_k: "dimension mismatch",
    )
    with pytest.raises(DimensionMismatch):
        dimension_guard.assert_embedding_dimension_compatible(collection, MagicMock())


def test_assert_node_in_org_requires_active_org(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.org.context import set_active_org_id
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    set_active_org_id(None)
    with pytest.raises(OrgIsolationError):
        assert_node_in_org("any-node", None)
