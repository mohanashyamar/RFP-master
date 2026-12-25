"""F7 kernel slice: archive restore, manager LRU, streaming, ingest hardening."""

from __future__ import annotations

import asyncio
import os
from collections import OrderedDict
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from local_rag.generation.cache import (
    get_cached_generation_pipeline,
    invalidate_generation_pipeline_cache,
)
from local_rag.generation.pipeline import GenerateResult, _citations_from_results
from local_rag.index.types import SearchResult
from local_rag.ingest.incremental import apply_incremental_ingest
from local_rag.ingest.pipeline import IngestPipeline
from local_rag.ingest.types import IngestResult
from local_rag.workspace import project_factory as pf


def test_list_and_restore_archived_project(tmp_path, monkeypatch) -> None:
    projects_root = tmp_path / "projects"
    project_id = "demo-kb"
    live = projects_root / project_id
    live.mkdir(parents=True)
    (live / "kb.project.yaml").write_text("project_id: demo-kb\n", encoding="utf-8")
    archive = projects_root / f"{project_id}{pf.ARCHIVE_SUFFIX}"
    live.rename(archive)
    monkeypatch.setattr(pf, "project_dir", lambda pid: projects_root / pid)
    assert pf.list_archived_projects() == [project_id]
    pf.restore_collection_project(project_id)
    assert live.is_dir()
    assert not archive.exists()
    assert pf.list_archived_projects() == []


def test_incremental_unchanged_count_excludes_new_hashes(monkeypatch) -> None:
    monkeypatch.setattr(
        "local_rag.ingest.chunk_meta.scope_fields_for_active_project",
        lambda: {"org_id": "org-test", "project_id": "proj-test"},
    )
    monkeypatch.setattr(
        "local_rag.security.document_acl.acl_fields_for_ingest",
        lambda: {"access_mode": "open"},
    )
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    org_token = set_active_org_id("org-test")
    collection = MagicMock()
    collection.get.return_value = {
        "ids": ["chunk_0", "chunk_1"],
        "metadatas": [
            {"content_hash": "hash_keep", "source": "doc.txt"},
            {"content_hash": "hash_remove", "source": "doc.txt"},
        ],
    }
    collection.count.return_value = 0
    call_order: list[str] = []

    def delete(ids) -> None:
        call_order.append("delete")

    collection.delete.side_effect = delete
    filepath = MagicMock()
    filepath.name = "doc.txt"
    filepath.suffix = ".txt"
    parsed = [
        {"embed_text": "kept", "content_hash": "hash_keep", "page": 1, "total": 1, "heading": ""},
        {"embed_text": "new", "content_hash": "hash_new", "page": 1, "total": 1, "heading": ""},
    ]
    captured_ids: list[str] = []
    store = MagicMock()

    def upsert(ids, _docs, _metas) -> None:
        captured_ids.extend(ids)
        call_order.append("add")

    def delete_ids(_ids) -> None:
        call_order.append("delete")

    store.upsert_batch.side_effect = upsert
    store.delete_by_ids.side_effect = delete_ids
    monkeypatch.setattr(
        "local_rag.ingest.incremental._resolve_dense_store",
        lambda _collection, _embedding: store,
    )

    _added, _deleted, unchanged, _new_ids, _removed_ids, _errors = apply_incremental_ingest(
        collection,
        MagicMock(),
        filepath,
        parsed,
        doc_hash="abc",
        ingested_at="2026-01-01T00:00:00Z",
        batch_add=lambda *_args, **_kwargs: None,
    )
    reset_active_org_id(org_token)
    assert unchanged == 1
    assert call_order == ["add", "delete"]
    assert captured_ids and all(i.startswith("chunk_") for i in captured_ids)


def test_manager_cache_evicts_oldest() -> None:
    import local_rag.vectorstore as vs_mod
    from local_rag.vectorstore import cache as cache_mod

    cache_mod._manager_cache.clear()
    managers = [MagicMock() for _ in range(4)]
    with patch.object(cache_mod, "VectorStoreManager", side_effect=managers, autospec=True):
        with patch.object(cache_mod, "_snapshot_cache_key", side_effect=["k1", "k2", "k3", "k4"], autospec=True):
            vs_mod.get_db()
            vs_mod.get_db()
            vs_mod.get_db()
            vs_mod.get_db()
    assert len(cache_mod._manager_cache) == cache_mod._MANAGER_CACHE_MAX
    assert managers[0].reset_binding.called


def test_citations_from_results_dedupes_sources() -> None:
    ranked = [
        SearchResult("a", "one.pdf", "pdf", 1, 0.9),
        SearchResult("b", "one.pdf", "pdf", 2, 0.8),
        SearchResult("c", "two.pdf", "pdf", 1, 0.7),
    ]
    assert _citations_from_results(ranked) == ["one.pdf", "two.pdf"]


def test_generation_pipeline_cache_reuses_instance() -> None:
    invalidate_generation_pipeline_cache()
    manifest = {"project_id": "p1", "generation": {"template_id": "general-qa"}}
    with patch("local_rag.generation.pipeline.validate_generation_config", return_value=[], autospec=True):
        with patch("local_rag.generation.pipeline.generation_from_manifest", autospec=True) as gen_from:
            gen_from.return_value = MagicMock(enabled=False)
            first = get_cached_generation_pipeline(manifest)
            second = get_cached_generation_pipeline(manifest)
    assert first is second


def test_generate_stream_async_yields_deltas() -> None:
    asyncio.run(_run_stream_test())


async def _run_stream_test() -> None:
    from local_rag import llm

    lines = [
        'data: {"choices":[{"delta":{"content":"Hel"}}]}',
        "data: [DONE]",
    ]

    class FakeStream:
        def __init__(self, _lines):
            self._lines = _lines

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            for line in self._lines:
                yield line

    class FakeClient:
        def __init__(self, *_args, **_kwargs):
            """Test double; accepts httpx.AsyncClient constructor args."""

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def stream(self, *args, **kwargs):
            return FakeStream(lines)

    with patch.object(llm, "_resolve_llm_connection", return_value=("openai", "key", "gpt-4", ""), autospec=True):
        with patch("local_rag.llm.httpx.AsyncClient", FakeClient):
            tokens = []
            async for piece in llm.generate_stream_async("q", "ctx"):
                tokens.append(piece)
    assert tokens == ["Hel"]


def test_ingest_pipeline_run_async_delegates() -> None:
    expected = IngestResult(added=1, deleted=0, unchanged=0)
    pipeline = IngestPipeline()

    async def _run() -> IngestResult:
        with patch.object(pipeline, "run", return_value=expected, autospec=True) as mock_run:
            actual = await pipeline.run_async(["file.pdf"])
        assert actual == expected
        mock_run.assert_called_once()
        return actual

    asyncio.run(_run())


def test_generation_llm_env_does_not_mutate_os_environ() -> None:
    from local_rag.generation.config import GenerationConfig
    from local_rag.generation.runtime import generation_llm_env

    before = dict(os.environ)
    cfg = GenerationConfig(enabled=True, provider="openai", model="gpt-4")
    with patch("local_rag.generation.runtime.get_credential_secret", return_value=None, autospec=True):
        with generation_llm_env(cfg):
            ...  # Context entry/exit must not mutate os.environ when credentials are absent.
    assert os.environ == before


def test_ingest_on_progress_callback() -> None:
    events: list[tuple[str, int, int]] = []

    def on_progress(phase: str, completed: int, total: int) -> None:
        events.append((phase, completed, total))

    with patch("local_rag.org.isolation.require_org_id", autospec=True), patch(
        "local_rag.ingest.build_db.build_database",
        autospec=True,
    ) as mock_build:
        mock_build.return_value = IngestResult(added=0, deleted=0, unchanged=0)
        IngestPipeline().run(["a.pdf"], on_progress=on_progress)
    mock_build.assert_called_once()
    assert mock_build.call_args.kwargs["on_progress"] is on_progress
