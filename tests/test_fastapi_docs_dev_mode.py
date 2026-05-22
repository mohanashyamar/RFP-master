"""OpenAPI docs URLs follow LOCAL_RAG_DEV_MODE in factory."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from fastapi import APIRouter

from local_rag.adapters.fastapi.factory import create_bench_app


def test_openapi_disabled_when_not_dev_mode() -> None:
    captured: dict = {}

    def fake_fastapi(**kwargs):
        captured.update(kwargs)
        app = MagicMock()
        app.state = MagicMock()
        app.add_middleware = MagicMock()
        app.include_router = MagicMock()
        return app

    engine = MagicMock()
    engine.bootstrap.return_value = True
    with (
        patch("local_rag.adapters.fastapi.factory.is_dev_mode", return_value=False),
        patch("local_rag.adapters.fastapi.factory.FastAPI", side_effect=fake_fastapi),
        patch("api.middleware.api_key.ApiKeyMiddleware", MagicMock()),
    ):
        create_bench_app(
            title="Test",
            description="Test",
            version="0.0.1",
            routers=[APIRouter()],
            engine=engine,
        )
    assert captured["docs_url"] is None
    assert captured["redoc_url"] is None
    assert captured["openapi_url"] is None


def test_openapi_enabled_in_dev_mode() -> None:
    captured: dict = {}

    def fake_fastapi(**kwargs):
        captured.update(kwargs)
        app = MagicMock()
        app.state = MagicMock()
        app.add_middleware = MagicMock()
        app.include_router = MagicMock()
        return app

    engine = MagicMock()
    engine.bootstrap.return_value = True
    with (
        patch("local_rag.adapters.fastapi.factory.is_dev_mode", return_value=True),
        patch("local_rag.adapters.fastapi.factory.FastAPI", side_effect=fake_fastapi),
        patch("api.middleware.api_key.ApiKeyMiddleware", MagicMock()),
    ):
        create_bench_app(
            title="Test",
            description="Test",
            version="0.0.1",
            routers=[APIRouter()],
            engine=engine,
        )
    assert captured["docs_url"] == "/docs"
    assert captured["redoc_url"] == "/redoc"
    assert captured["openapi_url"] == "/openapi.json"
