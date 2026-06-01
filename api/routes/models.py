"""Model catalog API — lists models available via the model-server."""

from __future__ import annotations

from fastapi import APIRouter

from local_rag.design.models_catalog import list_offline_models
from local_rag.models.routing import resolve_embedding_server_url, resolve_reranker_server_url

router = APIRouter(prefix="/api/models", tags=["models"])


@router.get("/local")
async def list_local_models() -> dict:
    """
    Return catalog models with live availability from model-server /capabilities.
    """
    models = []
    for row in list_offline_models():
        model_id = row["id"]
        if row["role"] == "embedding":
            server_url = resolve_embedding_server_url(model_id)
        else:
            server_url = resolve_reranker_server_url(model_id)
        models.append({
            "model_id": model_id,
            "role": row["role"],
            "server_url": server_url.strip() or None,
            "installed": row.get("installed", False),
            "ready": row.get("ready", False),
            "status": row.get("status"),
            "server_id": row.get("server_id"),
        })
    return {"models": models}


@router.get("/local/{model_id:path}/status")
async def local_model_status(model_id: str) -> dict:
    for row in list_offline_models():
        if row["id"] == model_id:
            return {
                "model_id": model_id,
                "installed": row.get("installed", False),
                "ready": row.get("ready", False),
                "status": row.get("status"),
                "server_id": row.get("server_id"),
            }
    return {"model_id": model_id, "installed": False, "ready": False, "status": "unknown"}
