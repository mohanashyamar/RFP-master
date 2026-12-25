"""RAGApp startup/shutdown lifecycle."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.core.app import RAGApp
from local_rag.core.config_builder import from_env
from local_rag.core.context import RAGContext
from local_rag.org.context import get_active_org_id, reset_active_org_id, set_active_org_id


def test_rag_app_startup_shutdown_hooks() -> None:
    app = RAGApp()
    events: list[str] = []

    @app.on("before_startup")
    def _before() -> None:
        events.append("before_startup")

    @app.on("after_startup")
    def _after(ok: bool) -> None:
        events.append(f"after_startup:{ok}")

    @app.on("after_shutdown")
    def _shutdown() -> None:
        events.append("after_shutdown")

    mock_engine = MagicMock()
    mock_engine.bootstrap.return_value = True
    with patch("local_rag.runtime.bootstrap.bootstrap_runtime"), patch(
        "local_rag.core.context_builder.RAGContextBuilder.from_config",
    ) as mock_ctx, patch(
        "local_rag.engine.RetrievalEngine.from_context",
        return_value=mock_engine,
    ):
        mock_ctx.return_value = RAGContext(
            config=from_env(),
            index_backend=MagicMock(is_ready=lambda: True),
            reranker=MagicMock(is_ready=lambda: True),
            llm=MagicMock(),
        )
        ok = app.startup(apply_active_project=False)
    assert ok is True
    assert events[0] == "before_startup"
    assert "after_startup:True" in events
    app.shutdown()
    assert "after_shutdown" in events
    assert app.health()["started"] is False


def test_rag_app_ingest_and_search_hooks(tmp_path: Path) -> None:
    app = RAGApp()
    ingest_events: list[str] = []
    search_events: list[str] = []

    @app.on("before_ingest")
    def _before_ingest(paths, **kwargs) -> None:
        ingest_events.append(f"before_ingest:{len(paths)}")

    @app.on("after_ingest")
    def _after_ingest(result) -> None:
        ingest_events.append(f"after_ingest:{result.added}")

    @app.on("before_search")
    def _before_search(query: str) -> None:
        search_events.append(f"before_search:{query}")

    @app.on("after_search")
    def _after_search(outcome) -> None:
        search_events.append(f"after_search:{outcome.status}")

    mock_engine = MagicMock()
    mock_engine.bootstrap.return_value = True
    mock_outcome = MagicMock()
    mock_outcome.status = "ok"
    mock_engine.search.return_value = mock_outcome
    mock_ingest_result = MagicMock()
    mock_ingest_result.added = 3

    with patch("local_rag.runtime.bootstrap.bootstrap_runtime"), patch(
        "local_rag.core.context_builder.RAGContextBuilder.from_config",
    ) as mock_ctx, patch(
        "local_rag.engine.RetrievalEngine.from_context",
        return_value=mock_engine,
    ), patch(
        "local_rag.core.app.IngestPipeline.from_context",
    ) as mock_ingest_cls:
        mock_ctx.return_value = RAGContext(
            config=from_env(),
            index_backend=MagicMock(is_ready=lambda: True),
            reranker=MagicMock(is_ready=lambda: True),
            llm=MagicMock(),
        )
        inner_pipeline = MagicMock()
        inner_pipeline._ctx = mock_ctx.return_value
        inner_pipeline.run.return_value = mock_ingest_result
        mock_ingest_cls.return_value = inner_pipeline
        app.startup(apply_active_project=False)
        pipeline = app.ingest_pipeline()
        pipeline.run([str(tmp_path / "doc.pdf")])
        app.search("hello", max_results=5)

    assert ingest_events == ["before_ingest:1", "after_ingest:3"]
    assert search_events == ["before_search:hello", "after_search:ok"]


def test_bootstrap_runtime_does_not_seed_single_org_context(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.runtime.bootstrap import bootstrap_runtime

    def _raise_skip_active_context() -> None:
        raise RuntimeError("skip active context")

    monkeypatch.setattr("local_rag.runtime_config.resolver.reload_runtime_config", lambda: {})
    monkeypatch.setattr("local_rag.core.config_builder.refresh_active_rag_config", lambda: None)
    monkeypatch.setattr("local_rag.core.active_context.set_active_context", lambda _ctx: None)
    monkeypatch.setattr("local_rag.core.active_context.clear_active_context", lambda: None)
    monkeypatch.setattr(
        "local_rag.core.context_builder.RAGContextBuilder.from_env",
        _raise_skip_active_context,
    )
    monkeypatch.setattr("local_rag.db_crypto.validate_encryption_key_at_startup", lambda: None)
    monkeypatch.setattr("local_rag.runtime.bootstrap._log_vector_storage_warnings", lambda: None)

    token = set_active_org_id(None)
    try:
        with pytest.raises(RuntimeError, match="skip active context"):
            bootstrap_runtime(apply_active_project=False)
        assert get_active_org_id() is None
    finally:
        reset_active_org_id(token)
