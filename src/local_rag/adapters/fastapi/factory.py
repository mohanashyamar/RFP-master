"""FastAPI factory for the SmartD REST API."""

from __future__ import annotations

import asyncio
import os
import traceback
import warnings
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from local_rag.core.app import RAGApp
from local_rag.engine import RetrievalEngine
from local_rag.logger import log
from local_rag.runtime.security_flags import freeze_runtime_security_flags
from local_rag.runtime.dev_mode import is_dev_mode
from api.middleware.api_key import ApiKeyMiddleware
from api.middleware.rate_limit import RateLimitMiddleware

_RATE_LIMIT_MIDDLEWARE_PATH = "api.middleware.rate_limit.RateLimitMiddleware"


def _api_key_middleware_class() -> type:
    configured = os.environ.get("API_KEY_MIDDLEWARE_CLASS", "").strip()
    if configured == _RATE_LIMIT_MIDDLEWARE_PATH:
        return RateLimitMiddleware
    if configured and configured != "api.middleware.api_key.ApiKeyMiddleware":
        log.warning(
            "Unknown API_KEY_MIDDLEWARE_CLASS %r — using ApiKeyMiddleware",
            configured,
        )
    return ApiKeyMiddleware


def _cors_allowed_origins() -> list[str]:
    raw = os.environ.get("CORS_ALLOWED_ORIGINS", "").strip()
    if raw:
        return [origin.strip() for origin in raw.split(",") if origin.strip()]
    if is_dev_mode():
        return ["http://localhost:3000"]
    return []


def _startup_failure_detail() -> str:
    return (
        "Embedding/reranker preload failed or vector store is not ready. "
        "Check logs and configuration."
    )


def _bootstrap_retrieval_engine(
    app: FastAPI,
    rag_app: RAGApp | None,
    retrieval_engine: RetrievalEngine | None,
) -> None:
    if retrieval_engine is None:
        assert rag_app is not None
        if not rag_app.startup(apply_active_project=True):
            detail = _startup_failure_detail()
            log.error(detail)
            raise RuntimeError(detail)
        app.state.rag_app = rag_app
        app.state.retrieval_engine = rag_app.retrieval_engine()
        return
    from local_rag.runtime.bootstrap import bootstrap_runtime
    bootstrap_runtime(apply_active_project=True)
    if not retrieval_engine.bootstrap():
        detail = _startup_failure_detail()
        log.error(detail)
        raise RuntimeError(detail)
    app.state.retrieval_engine = retrieval_engine


def _run_sync_db_and_bootstrap(
    app: FastAPI,
    *,
    rag_app: RAGApp | None,
    retrieval_engine: RetrievalEngine | None,
) -> None:
    """Blocking migrations, pools, and model preload — run off the event loop."""
    from local_rag.db.alembic_runner import run_alembic_upgrade, run_pgvector_alembic_upgrade
    from local_rag.db.postgres import init_postgres_at_startup
    from local_rag.db.pgvector_pool import init_pgvector_at_startup

    run_alembic_upgrade()
    run_pgvector_alembic_upgrade()
    init_postgres_at_startup()
    init_pgvector_at_startup()
    _bootstrap_retrieval_engine(app, rag_app, retrieval_engine)


def _run_sync_api_startup_tail(*, on_startup: Callable[[], None] | None) -> None:
    from local_rag.security.identity_env import validate_identity_environment
    from local_rag.runtime.security_flags import log_insecure_api_warning_if_enabled
    from local_rag.security.api_key_registry import warn_platform_scoped_api_keys
    from local_rag.security.bootstrap_policy import maybe_ensure_bootstrap_users
    from local_rag.vectorstore.chroma_client import ensure_workspace_orgs_chroma

    validate_identity_environment()
    log_insecure_api_warning_if_enabled()
    warn_platform_scoped_api_keys()
    maybe_ensure_bootstrap_users()
    ensured = ensure_workspace_orgs_chroma()
    if ensured:
        log.info("[chroma] ensured tenants for workspace orgs: %s", ", ".join(ensured))
    if on_startup is not None:
        on_startup()


async def _run_api_startup(
    app: FastAPI,
    *,
    rag_app: RAGApp | None,
    retrieval_engine: RetrievalEngine | None,
    on_startup: Callable[[], None] | None,
    title: str,
) -> None:
    log.info("=" * 55)
    log.info("  %s — starting up", title)
    log.info("=" * 55)
    await asyncio.to_thread(
        _run_sync_db_and_bootstrap,
        app,
        rag_app=rag_app,
        retrieval_engine=retrieval_engine,
    )
    from local_rag.db.postgres_async import init_async_postgres_at_startup
    from local_rag.db.pgvector_pool_async import init_async_pgvector_at_startup

    await init_async_postgres_at_startup()
    await init_async_pgvector_at_startup()
    await asyncio.to_thread(_run_sync_api_startup_tail, on_startup=on_startup)
    log.info("All models loaded. API is ready.")


async def _run_api_shutdown(
    *,
    rag_app: RAGApp | None,
    retrieval_engine: RetrievalEngine | None,
    on_shutdown: Callable[[], None] | None,
    title: str,
) -> None:
    from local_rag.db.postgres import close_postgres_pool
    from local_rag.db.pgvector_pool import close_pgvector_pool
    from local_rag.db.postgres_async import close_async_postgres_pool
    from local_rag.db.pgvector_pool_async import close_async_pgvector_pool

    close_postgres_pool()
    close_pgvector_pool()
    await close_async_postgres_pool()
    await close_async_pgvector_pool()
    if on_shutdown is not None:
        on_shutdown()
    if retrieval_engine is None:
        assert rag_app is not None
        rag_app.shutdown()
    log.info("%s shutting down.", title)


def _register_middleware(application: FastAPI, cors_origins: list[str] | None) -> None:
    from api.middleware.trial_readonly import TrialReadonlyMiddleware

    application.add_middleware(TrialReadonlyMiddleware)
    application.add_middleware(_api_key_middleware_class())
    application.add_middleware(RateLimitMiddleware)
    from api.middleware.request_log import RequestLoggingMiddleware
    from api.middleware.correlation_id import CorrelationIdMiddleware
    from api.middleware.security_headers import SecurityHeadersMiddleware

    application.add_middleware(RequestLoggingMiddleware)
    application.add_middleware(CorrelationIdMiddleware)
    application.add_middleware(SecurityHeadersMiddleware)
    allowed_hosts = os.environ.get("ALLOWED_HOSTS", "").strip()
    if allowed_hosts:
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        application.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=[host.strip() for host in allowed_hosts.split(",") if host.strip()],
        )
    from api.middleware.widget_cors import WidgetCorsMiddleware

    # Added before CORSMiddleware so it wraps it (outermost) and can answer widget preflights.
    application.add_middleware(WidgetCorsMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins or _cors_allowed_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "X-API-Key",
            "X-Org-Id",
            "X-Correlation-ID",
            "X-Metrics-Token",
        ],
    )


def create_api_app(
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
    freeze_runtime_security_flags()
    rag_app = RAGApp() if engine is None else None
    retrieval_engine = engine

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await _run_api_startup(
            app,
            rag_app=rag_app,
            retrieval_engine=retrieval_engine,
            on_startup=on_startup,
            title=title,
        )
        yield
        await _run_api_shutdown(
            rag_app=rag_app,
            retrieval_engine=retrieval_engine,
            on_shutdown=on_shutdown,
            title=title,
        )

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
    _register_middleware(application, cors_origins)

    from api.exception_handlers import register_api_exception_handlers

    register_api_exception_handlers(application)

    @application.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        tb_str = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).strip()
        correlation_id = getattr(request.state, "correlation_id", None)
        log.error(
            "Unhandled exception on %s %s\n%s",
            request.method,
            request.url.path,
            tb_str,
        )
        content: dict[str, str] = {"detail": "Internal server error. Check server logs."}
        if correlation_id:
            content["correlation_id"] = str(correlation_id)
        return JSONResponse(status_code=500, content=content)

    for router in routers:
        application.include_router(router)
    from local_rag.telemetry.setup import setup_prometheus, setup_telemetry

    setup_telemetry(application)
    setup_prometheus(application)
    return application


def create_bench_app(*args, **kwargs) -> FastAPI:
    """Deprecated alias for :func:`create_api_app`."""
    warnings.warn(
        "create_bench_app is deprecated; use create_api_app",
        DeprecationWarning,
        stacklevel=2,
    )
    return create_api_app(*args, **kwargs)
