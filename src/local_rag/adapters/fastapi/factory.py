"""FastAPI factory for benchmark / REST surfaces."""

from __future__ import annotations

import importlib
import os
import traceback
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from local_rag.core.app import RAGApp
from local_rag.engine import RetrievalEngine
from local_rag.logger import log
from local_rag.runtime.dev_mode import is_dev_mode


def _load_middleware_class(dotted_path: str) -> type:
    module_path, class_name = dotted_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def _cors_allowed_origins() -> list[str]:
    raw = os.environ.get("CORS_ALLOWED_ORIGINS", "").strip()
    if raw:
        return [origin.strip() for origin in raw.split(",") if origin.strip()]
    if is_dev_mode():
        return ["http://localhost:3000", "http://localhost:3001"]
    return []


def create_bench_app(
    *,
    title: str,
    description: str,
    version: str,
    routers: list[APIRouter],
    engine: RetrievalEngine | None = None,
    on_startup: Callable[[], None] | None = None,
    on_shutdown: Callable[[], None] | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    """
    Build a FastAPI app with shared RetrievalEngine bootstrap.

    Product teams pass domain routers; the framework owns model preload lifecycle.
    """
    rag_app = RAGApp() if engine is None else None
    retrieval_engine = engine

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        log.info("=" * 55)
        log.info(f"  {title} — starting up")
        log.info("=" * 55)
        if retrieval_engine is None:
            if not rag_app.startup(apply_active_project=True):
                detail = (
                    "Embedding/reranker preload failed or vector store is not ready. "
                    "Check logs and configuration."
                )
                log.error(detail)
                raise RuntimeError(detail)
            app.state.rag_app = rag_app
            app.state.retrieval_engine = rag_app.retrieval_engine()
        else:
            from local_rag.runtime.bootstrap import bootstrap_runtime
            bootstrap_runtime(apply_active_project=True)
            if not retrieval_engine.bootstrap():
                detail = (
                    "Embedding/reranker preload failed or vector store is not ready. "
                    "Check logs and configuration."
                )
                log.error(detail)
                raise RuntimeError(detail)
            app.state.retrieval_engine = retrieval_engine
        if on_startup is not None:
            on_startup()
        log.info("All models loaded. API is ready.")
        yield
        if on_shutdown is not None:
            on_shutdown()
        if retrieval_engine is None:
            rag_app.shutdown()
        log.info(f"{title} shutting down.")

    dev_mode = is_dev_mode()
    application = FastAPI(
        title=title,
        description=description,
        version=version,
        lifespan=lifespan,
        docs_url="/docs" if dev_mode else None,
        redoc_url="/redoc" if dev_mode else None,
        openapi_url="/openapi.json" if dev_mode else None,
    )
    if retrieval_engine is not None:
        application.state.retrieval_engine = retrieval_engine
    middleware_path = os.environ.get(
        "API_KEY_MIDDLEWARE_CLASS",
        "api.middleware.api_key.ApiKeyMiddleware",
    )
    application.add_middleware(_load_middleware_class(middleware_path))
    from api.middleware.request_log import RequestLoggingMiddleware

    application.add_middleware(RequestLoggingMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins or _cors_allowed_origins(),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        tb_str = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).strip()
        log.error(
            "Unhandled exception on %s %s\n%s",
            request.method,
            request.url.path,
            tb_str,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Check server logs."},
        )

    for router in routers:
        application.include_router(router)
    return application
