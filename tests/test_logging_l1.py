"""Logging L1/L2/L4: request_id context, middleware, exception handler."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse
from starlette.routing import Route

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))


def test_log_request_id_in_context_and_filter() -> None:
    from local_rag.logger import (
        ContextInjectingFilter,
        get_log_context,
        log_request_id,
    )

    token = log_request_id.set("abc12345")
    try:
        assert get_log_context()["request_id"] == "abc12345"
        record = logging.LogRecord("rfp_system", logging.INFO, "", 0, "msg", (), None)
        assert ContextInjectingFilter().filter(record) is True
        assert record.request_id == "abc12345"
    finally:
        log_request_id.reset(token)


def test_in_memory_handler_includes_request_id_and_lineno() -> None:
    from local_rag.logger import InMemoryLogHandler, log_buffer, log_request_id

    log_buffer.clear()
    handler = InMemoryLogHandler()
    handler.setLevel(logging.INFO)
    token = log_request_id.set("req1234")
    try:
        record = logging.LogRecord("rfp_system", logging.INFO, __file__, 42, "hello", (), None)
        handler.emit(record)
    finally:
        log_request_id.reset(token)
    assert log_buffer
    entry = log_buffer[-1]
    assert entry["request_id"] == "req1234"
    assert entry["lineno"] == 42


def test_request_logging_middleware_skips_health() -> None:
    from api.middleware.request_log import RequestLoggingMiddleware

    async def homepage(_request):
        return JSONResponse({"ok": True})

    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)
    app.add_route("/api/health", homepage, methods=["GET"])
    client = TestClient(app)

    with patch("api.middleware.request_log.log") as mock_log:
        response = client.get("/api/health")
    assert response.status_code == 200
    mock_log.info.assert_not_called()


def test_request_logging_middleware_logs_latency() -> None:
    from api.middleware.request_log import RequestLoggingMiddleware

    async def homepage(_request):
        return JSONResponse({"ok": True})

    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)
    app.add_route("/api/demo", homepage, methods=["GET"])
    client = TestClient(app)

    with patch("api.middleware.request_log.log") as mock_log:
        response = client.get("/api/demo")
    assert response.status_code == 200
    mock_log.info.assert_called_once()
    args = mock_log.info.call_args[0]
    assert args[0] == "%s %s → %d  (%d ms) [req=%s]"
    assert args[1] == "GET"
    assert args[2] == "/api/demo"
    assert args[3] == 200


def test_factory_registers_exception_handler() -> None:
    from fastapi import APIRouter
    from local_rag.adapters.fastapi.factory import create_bench_app

    router = APIRouter()

    @router.get("/boom")
    async def boom() -> None:
        raise RuntimeError("test boom")

    with patch("local_rag.adapters.fastapi.factory.RAGApp") as mock_rag:
        instance = mock_rag.return_value
        instance.startup.return_value = True
        instance.retrieval_engine.return_value = None
        app = create_bench_app(
            title="Test",
            description="Test",
            version="0",
            routers=[router],
        )
    client = TestClient(app, raise_server_exceptions=False)
    with patch("local_rag.adapters.fastapi.factory.log") as mock_log:
        response = client.get("/boom")
    assert response.status_code == 500
    assert response.json()["detail"] == "Internal server error. Check server logs."
    mock_log.error.assert_called()
