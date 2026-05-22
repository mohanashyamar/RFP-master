"""Local HuggingFace model folder API."""

from __future__ import annotations
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_502,
    RESPONSE_503,
)


from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from local_rag.compatibility.stacks import clear_compatibility_caches
from local_rag.logger import log
from local_rag.models import download_model, is_installed, list_installed
from local_rag.models.downloader import uninstall_model

router = APIRouter(prefix="/api/models", tags=["models"])


class DownloadModelRequest(BaseModel):
    model_id: str = Field(..., min_length=1, max_length=256)


@router.get("/local")
async def list_local_models() -> dict[str, Any]:
    records = list_installed()
    return {
        "models": [
            {
                "model_id": r.model_id,
                "path": str(r.path),
                "sha256": r.sha256,
                "installed": True,
            }
            for r in records
        ],
    }


@router.get("/local/{model_id:path}/status")
async def local_model_status(model_id: str) -> dict[str, Any]:
    return {"model_id": model_id, "installed": is_installed(model_id)}


@router.post("/download", responses=RESPONSE_500)
async def post_download_model(req: DownloadModelRequest) -> dict[str, Any]:
    try:
        path = download_model(req.model_id)
    except Exception as exc:
        log.error(f"Model download failed model_id={req.model_id!r}: {exc}")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    clear_compatibility_caches()
    return {"model_id": req.model_id, "path": str(path), "installed": True}


@router.delete("/local/{model_id:path}", responses=RESPONSE_404)
async def delete_local_model(model_id: str) -> dict[str, Any]:
    if not uninstall_model(model_id):
        raise HTTPException(status_code=404, detail="Model not installed.")
    clear_compatibility_caches()
    return {"model_id": model_id, "installed": False}
