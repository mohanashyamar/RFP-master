"""Regression tests for confirmed logic-audit bugs."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from local_rag.index.bm25_store import _metadata_matches_where
from local_rag.index.types import SearchDiagnostics, SearchResult
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.vectorstore.query_cache import HybridQueryCache


def _hit(score: float = 0.9) -> SearchResult:
    return SearchResult(
        document="policy text",
        source="policy.md",
        doc_type="MD",
        page=1,
        vector_score=score,
        rerank_score=score,
        chunk_id="chunk-1",
    )


def test_query_cache_key_changes_with_active_collection(monkeypatch: pytest.MonkeyPatch) -> None:
    cache = HybridQueryCache(maxsize=4)
    cfg = MagicMock()
    cfg.active_vector_db_path.return_value = "/tmp/org-a/vector_db"
    cfg.active_bm25_path.return_value = "/tmp/org-a/bm25/lib-a"
    cfg.active_collection_name.return_value = "lib_a_kb"
    cfg.active_tenant.return_value = "org-a"
    cfg.active_database.return_value = "org-a_db"
    monkeypatch.setattr("local_rag.runtime_config.access.active_rag_config", lambda: cfg)
    key_a = cache.make_key(embedding_model="m", query="policy", top_k=5, where={"org_id": {"$eq": "org-a"}})
    cfg.active_collection_name.return_value = "lib_b_kb"
    cfg.active_bm25_path.return_value = "/tmp/org-a/bm25/lib-b"
    key_b = cache.make_key(embedding_model="m", query="policy", top_k=5, where={"org_id": {"$eq": "org-a"}})
    assert key_a != key_b


def test_scoped_search_drops_no_match_hits() -> None:
    from local_rag.workspace.scoped_search import execute_scoped_search

    manifest = MagicMock()
    manifest.to_dict.return_value = {"project_id": "p1", "index": {}}
    registry = MagicMock()
    registry.is_org_stopped.return_value = False
    weak = RetrievalOutcome(
        status="no_match",
        message="below threshold",
        results=[_hit(0.1)],
        metadata=RetrievalMetadata(1, 0, 1, 1, 1, 1.0, 1.0, 2.0, 0.1, False),
    )
    with (
        patch("local_rag.org_registry.get_org_registry", return_value=registry, autospec=True),
        patch("local_rag.workspace.scoped_search.filter_project_ids_for_org", return_value=["p1"], autospec=True),
        patch("local_rag.workspace.scoped_search._org_id_for_project_ids", return_value="org-1", autospec=True),
        patch("local_rag.workspace.access.filter_projects_with_read_access", return_value=["p1"], autospec=True),
        patch("local_rag.workspace.scoped_search.load_manifest", return_value=manifest, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.load", autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.is_ready", return_value=True, autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.sync_vectorstore_if_kb_rebuilt_externally", autospec=True),
        patch("local_rag.workspace.scoped_search.vectorstore.status", autospec=True) as mock_status,
        patch("local_rag.workspace.scoped_search.execute_retrieval", return_value=weak, autospec=True),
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
        patch("local_rag.workspace.scoped_search.RuntimeSnapshot.from_manifest", return_value=MagicMock(), autospec=True),
        patch("local_rag.workspace.scoped_search.RAGContext.for_snapshot", return_value=MagicMock(), autospec=True),
        patch("local_rag.retrieval.http_audit.audit_retrieval_outcome", autospec=True),
    ):
        mock_status.return_value = MagicMock(chunk_count=5)
        outcome = execute_scoped_search(["p1"], query="policy", max_results=3)
    assert outcome.status == "no_match"
    assert outcome.hits == []


def test_multi_hop_keeps_successful_primary_diagnostics() -> None:
    from local_rag.retrieval.multi_hop_search import run_multi_hop_search

    primary = SearchDiagnostics(variant_count=1, variant_failures=0, candidate_count=2)
    failed_hop = SearchDiagnostics(variant_count=1, variant_failures=1, candidate_count=0)
    expansion = SimpleNamespace(search_variants=["encryption standard"])
    with (
        patch("local_rag.vectorstore.expand_query_for_search", return_value=expansion, autospec=True),
        patch("local_rag.vectorstore.search_with_diagnostics", return_value=([], failed_hop), autospec=True),
    ):
        _merged, diagnostics, _ms = run_multi_hop_search(
            subqueries=["the encryption standard"],
            query_variants=None,
            max_results=3,
            where=None,
            rrf_dense_weight=None,
            rrf_sparse_weight=None,
            query_variant_mode="smart",
            raw_results=[_hit()],
            retrieval_ms=1.0,
            diagnostics=primary,
        )
    assert diagnostics.variant_failures < diagnostics.variant_count
    assert diagnostics.candidate_count == 2


def test_streaming_chunk_ids_continue_across_windows() -> None:
    from local_rag.ingest.incremental import _build_incremental_add_batch, deterministic_chunk_id

    item = {"embed_text": "same", "content_hash": "abc"}
    seen: list[int] = []

    def _meta(_item, **kwargs):
        seen.append(kwargs["chunk_index"])
        return {"chunk_index": kwargs["chunk_index"]}

    with patch("local_rag.ingest.incremental.chunk_item_to_index_meta", side_effect=_meta, autospec=True):
        _texts, _metas, first_ids = _build_incremental_add_batch(
            [item],
            source_name="doc.pdf",
            file_type="pdf",
            doc_hash="doc",
            ingested_at="now",
            scope_fields={"org_id": "org-a"},
            index_offset=0,
        )
        _texts, _metas, second_ids = _build_incremental_add_batch(
            [item],
            source_name="doc.pdf",
            file_type="pdf",
            doc_hash="doc",
            ingested_at="now",
            scope_fields={"org_id": "org-a"},
            index_offset=1,
        )
    assert seen == [0, 1]
    assert first_ids == [deterministic_chunk_id("doc.pdf", "abc", 0, org_id="org-a")]
    assert second_ids == [deterministic_chunk_id("doc.pdf", "abc", 1, org_id="org-a")]
    assert first_ids != second_ids


def test_pdf_prose_excludes_table_characters() -> None:
    from local_rag.ingest.parse_files import _page_text_excluding_tables

    class _Filtered:
        def extract_text(self) -> str:
            return "Intro paragraph about retention."

    class _Page:
        def find_tables(self):
            return [SimpleNamespace(bbox=(0, 0, 100, 40))]

        def extract_text(self) -> str:
            return "Intro paragraph about retention. Vendor B 12"

        def filter(self, predicate):
            inside = {"object_type": "char", "x0": 10, "x1": 20, "top": 10, "bottom": 20}
            outside = {"object_type": "char", "x0": 10, "x1": 20, "top": 50, "bottom": 60}
            assert predicate(inside) is False
            assert predicate(outside) is True
            return _Filtered()

    assert _page_text_excluding_tables(_Page()) == "Intro paragraph about retention."


def test_bm25_contains_rejects_partial_token() -> None:
    where = {"absent_in": {"$contains": "Vendor B"}}
    assert _metadata_matches_where({"absent_in": ["Vendor B", "Vendor C"]}, where) is True
    assert _metadata_matches_where({"absent_in": "Vendor B, Vendor C"}, where) is True
    assert _metadata_matches_where({"absent_in": "Vendor B extra"}, where) is False


def test_reindex_flag_reads_ingest_state_fingerprint(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.services import ingest_reindex_flag

    manifest = MagicMock()
    manifest.to_dict.return_value = {"ingest": {}}
    marked: list[str] = []
    monkeypatch.setattr(ingest_reindex_flag, "mark_reindex_required", lambda project_id, **kwargs: marked.append(project_id))
    with (
        patch("local_rag.project.loader.load_manifest", return_value=manifest, autospec=True),
        patch("local_rag.ingest.ingest_config_fingerprint.ingest_config_fingerprint", return_value="new-fp", autospec=True),
        patch("local_rag.org.storage.resolve_project_org_context", return_value=("org-a", "node"), autospec=True),
        patch("local_rag.ingest.file_state.stored_ingest_config_fingerprint", return_value="old-fp", autospec=True),
    ):
        ingest_reindex_flag.evaluate_reindex_after_design_save("lib-a")
    assert marked == ["lib-a"]


def test_feedback_requires_org_access() -> None:
    from api.models import FeedbackRequest
    from api.routes.feedback import submit_feedback

    req = FeedbackRequest(rating=1, query="policy", project_id="lib-a")
    with (
        patch("api.routes.feedback.resolve_project_org_context", return_value=("org-a", "node"), autospec=True),
        patch("api.routes.feedback.get_active_org_id", return_value=None, autospec=True),
        patch("api.routes.feedback.require_org_reader", side_effect=HTTPException(status_code=403, detail="denied"), autospec=True),
        patch("api.routes.feedback.record_feedback", autospec=True) as stored,
    ):
        with pytest.raises(HTTPException) as exc_info:
            submit_feedback(req, None)
    assert exc_info.value.status_code == 403
    stored.assert_not_called()


def test_config_reload_failure_is_not_applied_live(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from api.routes import config as config_route

    env_path = tmp_path / ".env"
    env_path.write_text("QUERY_VARIANT_MODE=minimal\n", encoding="utf-8")
    monkeypatch.setattr(config_route, "_ENV_PATH", env_path)
    monkeypatch.setattr(config_route, "_reload_config_only", MagicMock(side_effect=RuntimeError("reload failed")))

    class _Body:
        updates = {"QUERY_VARIANT_MODE": "full"}

    result = config_route.update_config(_Body(), _=None)
    assert result["applied_live"] is False


def test_redis_org_slot_uses_atomic_script() -> None:
    from api.jobs.ingest_org_slot import reserve_redis_org_slot

    client = MagicMock()
    client.eval.return_value = 1
    assert reserve_redis_org_slot(client, "ingest:org:active:org-a", "lib-1", 1) is True
    client.eval.assert_called_once()
    client.scard.assert_not_called()


def test_webhook_retry_removes_item_after_success() -> None:
    from api.jobs.ingest_webhook_retry import deliver_retry

    client = MagicMock()
    order: list[str] = []
    client.lrem.side_effect = lambda *_a, **_k: order.append("remove")
    deliver_retry(
        client,
        retry_key="ingest:webhook:retry",
        raw="{}",
        entry={"url": "https://example.test/hook", "body": {}, "attempt": 1},
        post_webhook=lambda *_a, **_k: order.append("post"),
        retry_entry_builder=lambda **_k: "{}",
        resolve_policy=lambda _org: SimpleNamespace(max_attempts=3),
        log=MagicMock(),
    )
    assert order == ["post", "remove"]


def test_chroma_delete_by_source_scopes_active_org() -> None:
    import threading

    from local_rag.vectorstore.chroma_binding import VectorStoreManager

    mgr = VectorStoreManager.__new__(VectorStoreManager)
    mgr._lock = threading.RLock()
    coll = MagicMock()
    coll.count.side_effect = [4, 3]
    mgr._collection = coll
    with patch("local_rag.org.context.get_active_org_id", return_value="org-a", autospec=True):
        deleted = mgr.delete_by_source("file.pdf")
    coll.delete.assert_called_once_with(
        where={"$and": [{"source": {"$eq": "file.pdf"}}, {"org_id": {"$eq": "org-a"}}]}
    )
    assert deleted == 1


def test_scoped_stream_uses_resolved_pipeline_prompt() -> None:
    import asyncio

    from local_rag.workspace.scoped_generate import ScopedGenerateContext, ScopedGeneratePlan, stream_scoped_answer
    from local_rag.workspace.scoped_search import ScopedSearchOutcome, ScopedSearchSummary

    plan = ScopedGeneratePlan("scope", "org", "lib-a", "Lib", ["lib-a"])
    search = ScopedSearchOutcome(
        status="ok",
        message="",
        hits=[],
        project_ids=["lib-a"],
        summary=ScopedSearchSummary(1, 1, 0, 0),
    )
    retrieval = RetrievalOutcome(
        status="ok",
        message="ok",
        results=[_hit()],
        metadata=RetrievalMetadata(1, 0, 1, 1, 1, 1.0, 1.0, 2.0, 0.9, False),
    )
    ctx = ScopedGenerateContext(
        plan=plan,
        search_outcome=search,
        retrieval_outcome=retrieval,
        ranked_results=retrieval.results,
        manifest={"project_id": "lib-a", "generation": {"enabled": True, "answer_system": "manifest prompt"}},
    )
    seen: dict[str, str] = {}

    async def _stream(*_a, **kwargs):
        seen["system"] = kwargs.get("system") or ""
        yield "ok"

    pipeline = MagicMock()
    pipeline.config.enabled = True
    pipeline.config.user_template = "{{question}}\n{{context}}"
    pipeline.config.effective_system_prompt.return_value = "org resolved prompt"
    pipeline.config.max_output_tokens = 32
    pipeline.config.temperature = 0.2
    pipeline.compile_context.return_value = "context"

    async def _run() -> None:
        with (
            patch("local_rag.workspace.scoped_generate.GenerationPipeline", return_value=pipeline, autospec=True),
            patch("local_rag.workspace.scoped_generate.llm.generate_stream_async", side_effect=_stream, autospec=True),
            patch("local_rag.workspace.scoped_generate.generation_llm_env", autospec=True),
            patch("local_rag.generation.grounding.finalize_generated_answer", side_effect=lambda answer, _ctx: answer, autospec=True),
        ):
            tokens = []
            async for token in stream_scoped_answer(ctx, question="q"):
                tokens.append(token)
        assert tokens == ["ok"]

    asyncio.run(_run())
    assert seen["system"] == "org resolved prompt"


def test_collection_prompt_search_passes_org_filter() -> None:
    from api.services import org_prompt_config_service as svc

    captured: dict = {}

    def _capture(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(status="ok", results=[])

    with (
        patch.object(svc, "ensure_organization", autospec=True),
        patch.object(svc, "get_org_collection_prompt", return_value=SimpleNamespace(), autospec=True),
        patch("local_rag.vectorstore.is_ready", return_value=True, autospec=True),
        patch("local_rag.project.loader.load_manifest", return_value=MagicMock(), autospec=True),
        patch("local_rag.org.storage.require_project_org_id", return_value="org-a", autospec=True),
        patch("local_rag.retrieval.execute_retrieval_strict", side_effect=_capture, autospec=True),
        patch("local_rag.formatting.xml_delimited.compile_xml_context", return_value="", autospec=True),
    ):
        svc.test_collection_prompt("org-a", "policy", question="retention", project_id="lib-a")
    where = captured.get("where") or {}
    blob = str(where)
    assert "org-a" in blob
    assert "lib-a" in blob
