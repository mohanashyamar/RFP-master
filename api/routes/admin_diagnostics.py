"""T3 admin-only platform diagnostics."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from local_rag import config, vectorstore
from local_rag.core.app import RAGApp
from local_rag.health import disk_usage_for_path, probe_health
from api.deps.admin import require_platform_admin
from api.models import AdminDiagnosticsResponse

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _kernel_health(request: Request) -> dict:
    rag_app = getattr(request.app.state, "rag_app", None)
    if isinstance(rag_app, RAGApp):
        return rag_app.health()
    return probe_health(use_active_context=True).to_dict()


@router.get("/diagnostics", response_model=AdminDiagnosticsResponse)
def admin_diagnostics(
    request: Request,
    _: Annotated[None, Depends(require_platform_admin)],
) -> AdminDiagnosticsResponse:
    kb = vectorstore.status()
    kernel = _kernel_health(request)
    disk = disk_usage_for_path(config.active_vector_db_path())
    return AdminDiagnosticsResponse(
        ready=kb.ready,
        chunk_count=kb.chunk_count,
        source_files=list(kb.source_files),
        document_count=len(kb.source_files),
        embedding_model=kb.embedding_model,
        db_path=kb.db_path,
        message=kb.message or "",
        kernel=kernel,
        kernel_started=bool(kernel.get("started", False)),
        disk=disk,
    )
