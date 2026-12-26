"""Combined embed + rerank model server (Jenkins bge / jina component)."""

from __future__ import annotations

import gc
import hmac
import os
import threading
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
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
    model_auto_download_allowed,
    preload_enabled,
    scan_local_model_ids,
    server_id,
    startup_embedding_models,
    trust_remote_code_enabled,
)

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    _startup()
    yield


app = FastAPI(title="Nexus RAG Platform Model Server", lifespan=_lifespan)
_embedders: OrderedDict[str, Any] = OrderedDict()
_rerankers: OrderedDict[str, Any] = OrderedDict()
_lru_order: OrderedDict[tuple[str, str], None] = OrderedDict()
_cache_lock = threading.RLock()
_semaphore_lock = threading.Lock()
_inference_semaphore: threading.BoundedSemaphore | None = None
_inference_semaphore_limit: int = 0


def _max_loaded_models() -> int:
    raw = (os.getenv("MODEL_SERVER_MAX_LOADED_MODELS") or "2").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 2


def _max_concurrency() -> int:
    raw = (os.getenv("MODEL_SERVER_MAX_CONCURRENCY") or "4").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 4


def _get_inference_semaphore() -> threading.BoundedSemaphore:
    global _inference_semaphore, _inference_semaphore_limit
    limit = _max_concurrency()
    with _semaphore_lock:
        if _inference_semaphore is None or _inference_semaphore_limit != limit:
            _inference_semaphore = threading.BoundedSemaphore(limit)
            _inference_semaphore_limit = limit
        return _inference_semaphore


def _require_internal_auth(
    authorization: str | None = Header(default=None),
) -> None:
    expected = (os.getenv("MODEL_SERVER_AUTH_TOKEN") or "").strip()
    if not expected:
        return
    raw = (authorization or "").strip()
    if not raw.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Model server authentication required.")
    provided = raw[7:].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Invalid model server authentication token.")


def _evict_lru_if_needed() -> None:
    limit = _max_loaded_models()
    evicted = False
    while len(_lru_order) > limit:
        (kind, old_id), _ = _lru_order.popitem(last=False)
        if kind == "embedding":
            _embedders.pop(old_id, None)
        else:
            _rerankers.pop(old_id, None)
        evicted = True
    if evicted:
        gc.collect()


def _touch_lru(kind: str, model_id: str) -> None:
    key = (kind, model_id)
    _lru_order[key] = None
    _lru_order.move_to_end(key)


class EmbedRequest(BaseModel):
    inputs: list[str]
    model: str | None = None


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    model: str | None = None
    top_n: int = 10
    instruction: str | None = None


class CatalogDownloadRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    repo_id: str = Field(..., min_length=1)
    local_dir: str = Field(..., min_length=1)


class CatalogFilesDeleteRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    model_class: str = Field(..., min_length=1)
    repo_id: str | None = None


def _local_files_only() -> bool:
    return not model_auto_download_allowed()


def _get_embedder(model_id: str) -> Any:
    mid = (model_id or default_embed_id()).strip()
    with _cache_lock:
        if mid in _embedders:
            _embedders.move_to_end(mid)
            _touch_lru("embedding", mid)
            return _embedders[mid]
        from sentence_transformers import SentenceTransformer

        encoder = SentenceTransformer(
            ensure_local_weights(mid, "embedding"),
            trust_remote_code=trust_remote_code_enabled(),
            local_files_only=_local_files_only(),
        )
        _embedders[mid] = encoder
        _touch_lru("embedding", mid)
        _evict_lru_if_needed()
        return encoder


def _get_reranker(model_id: str) -> Any:
    mid = (model_id or default_rerank_id()).strip()
    with _cache_lock:
        if mid in _rerankers:
            _rerankers.move_to_end(mid)
            _touch_lru("rerank", mid)
            return _rerankers[mid]
        from sentence_transformers import CrossEncoder

        cross = CrossEncoder(
            ensure_local_weights(mid, "reranking"),
            trust_remote_code=trust_remote_code_enabled(),
            local_files_only=_local_files_only(),
        )
        _rerankers[mid] = cross
        _touch_lru("rerank", mid)
        _evict_lru_if_needed()
        return cross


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
    with _cache_lock:
        embed_keys = sorted(_embedders.keys())
        rerank_keys = sorted(_rerankers.keys())
    return {
        "status": "ok",
        "ready": True,
        "server_id": server_id(),
        "loaded_embedding_models": embed_keys,
        "loaded_reranker_models": rerank_keys,
    }


@app.get("/capabilities", dependencies=[Depends(_require_internal_auth)])
def capabilities() -> dict[str, Any]:
    offline = not model_auto_download_allowed()
    with _cache_lock:
        embed_keys = sorted(_embedders.keys())
        rerank_keys = sorted(_rerankers.keys())
    return {
        "server_id": server_id(),
        "policy": "lazy_hf",
        "offline": offline,
        "max_loaded_models": _max_loaded_models(),
        "max_concurrency": _max_concurrency(),
        "defaults": {
            "embedding": default_embed_id(),
            "rerank": default_rerank_id(),
        },
        "local_models": scan_local_model_ids(),
        "loaded": {
            "embedding": embed_keys,
            "rerank": rerank_keys,
        },
    }


@app.post("/embed", dependencies=[Depends(_require_internal_auth)])
def embed(req: EmbedRequest) -> dict:
    if not req.inputs:
        return {"embeddings": []}
    model_id = (req.model or default_embed_id()).strip()
    sem = _get_inference_semaphore()
    with sem:
        encoder = _get_embedder(model_id)
        vectors = encoder.encode(req.inputs, normalize_embeddings=True).tolist()
    return {"embeddings": vectors}


@app.post("/rerank", dependencies=[Depends(_require_internal_auth)])
def rerank(req: RerankRequest) -> dict:
    if not req.documents:
        return {"results": []}
    model_id = (req.model or default_rerank_id()).strip()
    effective_query = (
        f"{req.instruction.strip()}\n{req.query}"
        if (req.instruction or "").strip()
        else req.query
    )
    sem = _get_inference_semaphore()
    with sem:
        cross = _get_reranker(model_id)
        pairs = [[effective_query, doc] for doc in req.documents]
        raw_scores = cross.predict(pairs).tolist()
    scores = [raw_scores] if isinstance(raw_scores, (int, float)) else raw_scores
    ranked = sorted(
        [{"index": idx, "score": float(scores[idx])} for idx in range(len(req.documents))],
        key=lambda row: row["score"],
        reverse=True,
    )
    return {"results": ranked[: max(1, req.top_n)]}


@app.post(
    "/catalog/download",
    status_code=202,
    dependencies=[Depends(_require_internal_auth)],
    responses={400: {"description": "Invalid catalog download request"}},
)
def catalog_download(req: CatalogDownloadRequest) -> dict[str, bool | str]:
    try:
        started = start_catalog_download(req.model_id, req.repo_id, req.local_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {"model_id": req.model_id, "started": started}


@app.get(
    "/catalog/download/{model_id}",
    dependencies=[Depends(_require_internal_auth)],
    responses={404: {"description": "Download job not found"}},
)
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


@app.delete(
    "/catalog/files",
    status_code=204,
    dependencies=[Depends(_require_internal_auth)],
    responses={400: {"description": "Invalid delete request"}},
)
def catalog_delete_files(req: CatalogFilesDeleteRequest) -> None:
    storage_ref = (req.repo_id or req.model_id).strip()
    try:
        delete_catalog_storage(storage_ref, req.model_class)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8002"))
