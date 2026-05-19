"""FastAPI factory for benchmark / REST surfaces."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from local_rag.engine import RetrievalEngine
from local_rag.logger import log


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
    retrieval_engine = engine or RetrievalEngine.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        log.info("=" * 55)
        log.info(f"  {title} — starting up")
        log.info("=" * 55)
        if not retrieval_engine.bootstrap():
            detail = (
                "Embedding/reranker preload failed or vector store is not ready. "
                "Check logs and configuration."
            )
            log.error(detail)
            raise RuntimeError(detail)
        if on_startup is not None:
            on_startup()
        log.info("All models loaded. API is ready.")
        yield
        if on_shutdown is not None:
            on_shutdown()
        log.info(f"{title} shutting down.")

    application = FastAPI(
        title=title,
        description=description,
        version=version,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    application.state.retrieval_engine = retrieval_engine
    from api.middleware.api_key import ApiKeyMiddleware
    application.add_middleware(ApiKeyMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins or ["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for router in routers:
        application.include_router(router)
    return application
