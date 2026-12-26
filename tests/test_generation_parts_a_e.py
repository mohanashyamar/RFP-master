"""Generation framework parts A–E: status, scoped LLM failure, API payloads."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

from local_rag.generation.pipeline import GenerationPipeline
from local_rag.generation.status import (
    GENERATION_FAILED_PREFIX,
    resolve_generation_api_status,
)
from local_rag.index.types import SearchResult
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.workspace.scoped_generate import (
    ScopedGenerateContext,
    ScopedGeneratePlan,
    ScopedSearchOutcome,
    ScopedSearchSummary,
    stream_scoped_answer,
)


def _ok_outcome() -> RetrievalOutcome:
    hit = SearchResult(
        document="doc",
        source="a.pdf",
        rerank_score=0.9,
        vector_score=0.8,
        doc_type="pdf",
        page=1,
        chunk_id="c1",
    )
    meta = RetrievalMetadata(1, 0, 1, 1, 1, 1.0, 1.0, 2.0, 0.9, False)
    return RetrievalOutcome(status="ok", message="", results=[hit], metadata=meta)


def test_resolve_generation_api_status_marks_llm_failure() -> None:
    assert resolve_generation_api_status("ok", f"{GENERATION_FAILED_PREFIX} timeout") == "generation_error"
    assert resolve_generation_api_status("no_match", "Information not found") == "no_match"


def test_pipeline_skips_llm_on_kb_not_ready() -> None:
    async def _run() -> None:
        bad = RetrievalOutcome(
            status="kb_not_ready",
            message="not ready",
            results=[],
            metadata=RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False),
        )
        pipeline = GenerationPipeline({"project_id": "demo", "generation": {"enabled": True}})
        with patch("local_rag.generation.pipeline.execute_retrieval", return_value=bad):
            with patch("local_rag.generation.pipeline.llm.generate_async", new_callable=AsyncMock) as mock_llm:
                result = await pipeline.retrieve_and_generate(question="hi")
        mock_llm.assert_not_called()
        assert abs(result.generation_ms - 0.0) < 1e-9
        assert "not ready" in (result.answer or "").lower()

    asyncio.run(_run())


def test_scoped_stream_yields_generation_failed_on_llm_error() -> None:
    async def _run() -> None:
        plan = ScopedGeneratePlan("n1", "team", "lib-a", "Library A", ["lib-a"])
        search = ScopedSearchOutcome(
            status="ok",
            message="",
            hits=[],
            project_ids=["lib-a"],
            summary=ScopedSearchSummary(1, 1, 0, 0),
        )
        retrieval = _ok_outcome()
        ctx = ScopedGenerateContext(
            plan=plan,
            search_outcome=search,
            retrieval_outcome=retrieval,
            ranked_results=retrieval.results,
            manifest={"project_id": "lib-a", "generation": {"enabled": True}},
        )

        async def _fail_stream(*_a, **_k):
            for _unused in ():
                yield _unused
            raise RuntimeError("llm down")

        with patch(
            "local_rag.workspace.scoped_generate.llm.generate_stream_async",
            return_value=_fail_stream(),
        ):
            tokens = []
            async for token in stream_scoped_answer(ctx, question="q"):
                tokens.append(token)
        joined = "".join(tokens)
        assert GENERATION_FAILED_PREFIX in joined
        assert "llm down" not in joined

    asyncio.run(_run())


def test_project_generate_payload_uses_generation_error_status() -> None:
    from api.routes.generate import GenerateRequest
    from api.services.project_generate import _results_payload

    req = GenerateRequest(question="q", max_results=3)
    payload = _results_payload(
        req,
        _ok_outcome(),
        f"{GENERATION_FAILED_PREFIX} down",
        generation_ms=12.0,
    )
    assert payload["status"] == "generation_error"


def test_project_generate_where_scopes_project_for_org_store(monkeypatch) -> None:
    from api.routes.generate import GenerateRequest
    from api.services.project_generate import _where_from_request_for_project

    captured: dict[str, object] = {}

    def _fake_build_chroma_where(**kwargs):
        captured.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr(
        "local_rag.org.storage.resolve_vector_index_for_project",
        lambda _project_id, _index: {"path": "projects/_workspace/orgs/org-a/vector_db"},
    )
    monkeypatch.setattr(
        "local_rag.org.storage.require_project_org_id",
        lambda _project_id: "org-a",
    )
    monkeypatch.setattr(
        "api.services.project_generate.index_filter_from_request",
        lambda req, **kwargs: _fake_build_chroma_where(**kwargs),
    )
    req = GenerateRequest(question="q", max_results=3)
    result = _where_from_request_for_project(req, "project-a", type("M", (), {"index": {}})())
    assert result == {"ok": True}
    assert captured["project_scope"] == "project-a"
    assert captured["org_id"] == "org-a"
