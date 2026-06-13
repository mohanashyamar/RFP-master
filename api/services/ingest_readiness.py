"""Ingest preflight: block indexing until the embedding server can serve /embed."""

from __future__ import annotations

from fastapi import HTTPException

from local_rag.health import (
    embedding_not_ready_message,
    embedding_server_ready_for_ingest,
    embedding_server_required_for_model,
)
from local_rag.logger import log
from local_rag.models.routing import catalog_server_for_model, resolve_embedding_server_url


def _embedding_model_for_project(project_id: str | None) -> str:
    if project_id:
        from local_rag.project.loader import load_manifest

        manifest = load_manifest(project_id)
        if manifest is not None:
            return str(manifest.embedding.get("model", "") or "").strip()
    from local_rag import config

    return str(config.EMBEDDING_MODEL or "").strip()


def require_embedding_ready_for_ingest(project_id: str | None = None) -> None:
    model_id = _embedding_model_for_project(project_id)
    if not model_id:
        log.warning("Ingest blocked: embedding model not configured project_id=%s", project_id)
        raise HTTPException(
            status_code=503,
            detail="Embedding model is not configured for this library. Save library settings first.",
        )
    url = resolve_embedding_server_url(model_id)
    if not url:
        server = catalog_server_for_model(model_id)
        log.warning("Ingest blocked: no model-server URL project_id=%s model=%s server=%s", project_id, model_id, server)
        raise HTTPException(
            status_code=503,
            detail=(
                f"No model-server URL for embedding model '{model_id}' "
                f"(catalog server={server!r}). Set EMBEDDING_SERVER_URL or MODEL_SERVER_EMBED_URL."
            ),
        )
    if not embedding_server_required_for_model(model_id):
        return
    if embedding_server_ready_for_ingest(model_id=model_id):
        return
    log.warning("Ingest blocked: embedding server not ready project_id=%s model=%s", project_id, model_id)
    raise HTTPException(
        status_code=503,
        detail=embedding_not_ready_message(model_id=model_id, server_id=catalog_server_for_model(model_id)),
    )
