"""
api/main.py
-----------
FastAPI application entry-point for the RFP Knowledge Base API.
Run with: uvicorn api.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

import apps.rfp  # noqa: F401 — registers RFP domain synonym variants

from local_rag.adapters.fastapi.factory import create_bench_app
from api.routes import (
    bench,
    config,
    environment,
    generate,
    health,
    ingest,
    logs,
    models,
    projects,
    workspace,
    builder,
    providers,
    rfp,
    search,
    templates,
    v1,
)

app = create_bench_app(
    title="RFP Knowledge Base API",
    description=(
        "Hybrid RAG retrieval pipeline (Chroma dense + BM25 sparse + CrossEncoder rerank) "
        "for RFP automation. Returns ranked knowledge-base chunks; answer synthesis is "
        "delegated to the caller's LLM."
    ),
    version="1.0.0",
    routers=[
        v1.router,
        health.router,
        bench.router,
        search.router,
        ingest.router,
        config.router,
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
    ],
)
