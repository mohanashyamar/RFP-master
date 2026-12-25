"""Combined embed + rerank model server (Jenkins bge / jina component)."""

from __future__ import annotations

import threading
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from catalog_download import (
    delete_catalog_storage,
    ensure_local_weights,
    get_catalog_download_progress,
    start_catalog_download,
)
from common import (
    default_embed_id,
    default_rerank_id,
    download_on_start_enabled,
    listen_host,
    listen_port,
    log_model_load_context,
    preload_enabled,
    scan_local_model_ids,
    server_id,
    startup_embedding_models,
)

app = FastAPI(title="Nexus RAG Platform Model Server")
_embedders: dict[str, Any] = {}
_rerankers: dict[str, Any] = {}
_embedder_lock = threading.Lock()
_reranker_lock = threading.Lock()


class EmbedRequest(BaseModel):
    inputs: list[str]
    model: str | None = None


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    model: str | None = None
    top_n: int = 10


class CatalogDownloadRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    repo_id: str = Field(..., min_length=1)
    local_dir: str = Field(..., min_length=1)


class CatalogFilesDeleteRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    model_class: str = Field(..., min_length=1)


def _local_files_only() -> bool:
    from common import model_auto_download_allowed

    return not model_auto_download_allowed()


def _get_embedder(model_id: str) -> Any:
    mid = (model_id or default_embed_id()).strip()
    with _embedder_lock:
        if mid in _embedders:
            return _embedders[mid]
        from sentence_transformers import SentenceTransformer

        encoder = SentenceTransformer(
            ensure_local_weights(mid, "embedding"),
            trust_remote_code=True,
            local_files_only=_local_files_only(),
        )
        _embedders[mid] = encoder
        return encoder


def _get_reranker(model_id: str) -> Any:
    mid = (model_id or default_rerank_id()).strip()
    with _reranker_lock:
        if mid in _rerankers:
            return _rerankers[mid]
        from sentence_transformers import CrossEncoder

        cross = CrossEncoder(
            ensure_local_weights(mid, "reranking"),
            trust_remote_code=True,
            local_files_only=_local_files_only(),
        )
        _rerankers[mid] = cross
        return cross


@app.on_event("startup")
def _startup() -> None:
    from common import enforce_model_download_policy

    enforce_model_download_policy()
    log_model_load_context("combined")
    if download_on_start_enabled():
        for model_id in startup_embedding_models():
            ensure_local_weights(model_id, "embedding")
    if preload_enabled():
        _get_embedder(default_embed_id())
        _get_reranker(default_rerank_id())


@app.get("/health")
def health() -> dict[str, str | bool | list[str]]:
    return {
        "status": "ok",
        "ready": True,
        "server_id": server_id(),
        "loaded_embedding_models": sorted(_embedders.keys()),
        "loaded_reranker_models": sorted(_rerankers.keys()),
    }


@app.get("/capabilities")
def capabilities() -> dict[str, Any]:
    return {
        "server_id": server_id(),
        "policy": "lazy_hf",
        "defaults": {
            "embedding": default_embed_id(),
            "rerank": default_rerank_id(),
        },
        "local_models": scan_local_model_ids(),
        "loaded": {
            "embedding": sorted(_embedders.keys()),
            "rerank": sorted(_rerankers.keys()),
        },
    }


@app.post("/embed")
def embed(req: EmbedRequest) -> dict:
    model_id = (req.model or default_embed_id()).strip()
    encoder = _get_embedder(model_id)
    vectors = encoder.encode(req.inputs, normalize_embeddings=True).tolist()
    return {"embeddings": vectors}


@app.post("/rerank")
def rerank(req: RerankRequest) -> dict:
    model_id = (req.model or default_rerank_id()).strip()
    cross = _get_reranker(model_id)
    pairs = [[req.query, doc] for doc in req.documents]
    scores = cross.predict(pairs).tolist()
    ranked = sorted(
        [{"index": idx, "score": float(scores[idx])} for idx in range(len(req.documents))],
        key=lambda row: row["score"],
        reverse=True,
    )
    return {"results": ranked[: req.top_n]}


@app.post("/catalog/download", status_code=202, responses={400: {"description": "Invalid catalog download request"}})
def catalog_download(req: CatalogDownloadRequest) -> dict[str, bool | str]:
    try:
        started = start_catalog_download(req.model_id, req.repo_id, req.local_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {"model_id": req.model_id, "started": started}


@app.get("/catalog/download/{model_id}", responses={404: {"description": "Download job not found"}})
def catalog_download_progress(model_id: str) -> dict[str, str | int | None]:
    job = get_catalog_download_progress(model_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Download job not found.")
    return {
        "model_id": job.model_id,
        "repo_id": job.repo_id,
        "local_dir": job.local_dir,
        "status": job.status,
        "download_pct": job.pct,
        "error_message": job.error_message,
    }


@app.delete("/catalog/files", status_code=204, responses={400: {"description": "Invalid delete request"}})
def catalog_delete_files(req: CatalogFilesDeleteRequest) -> None:
    try:
        delete_catalog_storage(req.model_id, req.model_class)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8002"))
