"""
api/main.py
-----------
FastAPI application entry-point for the SmartD API.
Run with: uvicorn api.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

import apps.rfp  # noqa: F401 — registers RFP domain synonym variants

from local_rag.adapters.fastapi.factory import create_api_app
from api.routes import (
    admin_audit,
    admin_diagnostics,
    admin_keys,
    admin_ops,
    admin_organizations,
    auth,
    config,
    dev_stack,
    environment,
    feedback,
    generate,
    health,
    logs,
    models,
    organizations,
    mcp_config,
    org_query,
    project_ingest,
    project_query,
    project_runtime,
    projects,
    workspace,
    builder,
    providers,
    rfp,
    search,
    templates,
    v1,
)
from api.ingest_threads import join_active_ingest_threads
from local_rag.db.audit import shutdown_audit_worker
from api.services.org_runtime import shutdown_org_registry
from api.services.project_runtime import shutdown_project_registry


def _shutdown_runtimes() -> None:
    join_active_ingest_threads()
    shutdown_audit_worker()
    shutdown_org_registry()
    shutdown_project_registry()

app = create_api_app(
    title="SmartD API",
    description=(
        "Hybrid RAG retrieval pipeline (Chroma dense + BM25 sparse + CrossEncoder rerank) "
        "for SmartD knowledge bases. Returns ranked knowledge-base chunks; answer synthesis "
        "is delegated to the caller's LLM."
    ),
    version="1.0.0",
    routers=[
        auth.router,
        v1.router,
        health.router,
        feedback.router,
        search.router,
        config.router,
        dev_stack.router,
        generate.router,
        rfp.router,
        logs.router,
        projects.router,
        workspace.router,
        builder.router,
        environment.router,
        providers.router,
        templates.router,
        models.router,
        project_runtime.router,
        project_query.router,
        project_ingest.router,
        organizations.router,
        mcp_config.router,
        org_query.router,
        admin_diagnostics.router,
        admin_audit.router,
        admin_keys.router,
        admin_ops.router,
        admin_organizations.router,
    ],
    on_shutdown=_shutdown_runtimes,
)
