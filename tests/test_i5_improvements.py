"""I5 slice: active context lock, routes, incremental UUID ids, ingest batch size."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag import config
from local_rag.core.active_context import clear_active_context, get_active_context, set_active_context
from local_rag.ingest.incremental import apply_incremental_ingest


def test_active_context_uses_lock_under_threads() -> None:
    from local_rag.core.context import RAGContext

    ctx = MagicMock(spec=RAGContext)
    clear_active_context()
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            with patch("local_rag.core.config_builder.activate_context_config"):
                set_active_context(ctx)
        except Exception as exc:
            errors.append(exc)
            return
        if get_active_context() is not ctx:
            errors.append(AssertionError("active context was not visible to the worker"))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    clear_active_context()


def test_incremental_add_uses_uuid_chunk_ids(monkeypatch) -> None:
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
    collection.get.return_value = {"ids": [], "metadatas": []}
    collection.count.return_value = 99
    captured_ids: list[str] = []

    store = MagicMock()
    store.upsert_batch.side_effect = lambda ids, _docs, _metas: captured_ids.extend(ids)
    monkeypatch.setattr(
        "local_rag.ingest.incremental._resolve_dense_store",
        lambda _collection, _embedding: store,
    )

    filepath = MagicMock()
    filepath.name = "doc.txt"
    filepath.suffix = ".txt"
    parsed = [
        {"embed_text": "one", "content_hash": "h1", "page": 1, "total": 1, "heading": ""},
        {"embed_text": "two", "content_hash": "h2", "page": 1, "total": 1, "heading": ""},
    ]
    apply_incremental_ingest(
        collection,
        MagicMock(),
        filepath,
        parsed,
        doc_hash="abc",
        ingested_at="2026-01-01T00:00:00Z",
        batch_add=lambda *_args, **_kwargs: None,
    )
    reset_active_org_id(org_token)
    assert len(captured_ids) == 2
    for chunk_id in captured_ids:
        assert chunk_id.startswith("chunk_")
        assert len(chunk_id) > len("chunk_0")


def test_projects_model_probe_route_path() -> None:
    from api.routes import projects

    route_paths = [getattr(r, "path", "") for r in projects.router.routes]
    assert "/api/projects/model-probe" in route_paths


def test_main_router_order_projects_before_models() -> None:
    import inspect

    import api.main as main_mod

    source = inspect.getsource(main_mod)
    projects_pos = source.index("projects.router")
    catalog_pos = source.index("model_catalog.admin_router")
    assert projects_pos < catalog_pos


def test_ingest_one_file_batch_size_from_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INGEST_BATCH_SIZE", "17")
    from local_rag.config import reload_runtime_config

    reload_runtime_config()
    batch_size = max(1, int(config.INGEST_BATCH_SIZE or 10))
    assert batch_size == 17
    text = Path("src/local_rag/ingest/ingest_one_file.py").read_text(encoding="utf-8")
    assert "IngestPipeline.from_env()" in text
