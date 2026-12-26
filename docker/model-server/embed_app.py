"""Embedding-only model-server container."""

from __future__ import annotations

import threading
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI
from pydantic import BaseModel

from common import (
    InferenceLimiter,
    default_embed_id,
    enforce_model_download_policy,
    evict_ordered_cache,
    listen_host,
    listen_port,
    local_files_only,
    log_model_load_context,
    max_concurrency,
    max_loaded_models,
    model_auto_download_allowed,
    preload_enabled,
    require_internal_auth,
    require_local_weights,
    resolve_local_model_ref,
    scan_local_model_ids,
    server_id,
    trust_remote_code_enabled,
)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    enforce_model_download_policy()
    log_model_load_context("embed")
    if preload_enabled():
        _get_embedder(default_embed_id())
    yield


app = FastAPI(title="Nexus RAG Platform Embed Server", lifespan=_lifespan)
_embedders: OrderedDict[str, Any] = OrderedDict()
_lock = threading.RLock()
_inference_limiter = InferenceLimiter()


class EmbedRequest(BaseModel):
    inputs: list[str]
    model: str | None = None


def _get_embedder(model_id: str) -> Any:
    mid = (model_id or default_embed_id()).strip()
    with _lock:
        if mid in _embedders:
            _embedders.move_to_end(mid)
            return _embedders[mid]
        from sentence_transformers import SentenceTransformer

        resolved = resolve_local_model_ref(mid)
        require_local_weights(resolved, mid)
        encoder = SentenceTransformer(
            resolved,
            trust_remote_code=trust_remote_code_enabled(),
            local_files_only=local_files_only(),
        )
        _embedders[mid] = encoder
        _embedders.move_to_end(mid)
        evict_ordered_cache(_embedders, max_loaded_models())
        return encoder


@app.get("/health")
def health() -> dict[str, str | bool | list[str]]:
    with _lock:
        loaded = sorted(_embedders.keys())
    return {
        "status": "ok",
        "ready": True,
        "server_id": server_id(),
        "role": "embed",
        "loaded_embedding_models": loaded,
        "loaded_reranker_models": [],
    }


@app.get("/capabilities", dependencies=[Depends(require_internal_auth)])
def capabilities() -> dict[str, Any]:
    with _lock:
        loaded = sorted(_embedders.keys())
    return {
        "server_id": server_id(),
        "role": "embed",
        "policy": "lazy_hf",
        "offline": not model_auto_download_allowed(),
        "max_loaded_models": max_loaded_models(),
        "max_concurrency": max_concurrency(),
        "defaults": {"embedding": default_embed_id(), "rerank": ""},
        "local_models": scan_local_model_ids(),
        "loaded": {"embedding": loaded, "rerank": []},
    }


@app.post("/embed", dependencies=[Depends(require_internal_auth)])
def embed(req: EmbedRequest) -> dict:
    if not req.inputs:
        return {"embeddings": []}
    model_id = (req.model or default_embed_id()).strip()
    with _inference_limiter.get():
        encoder = _get_embedder(model_id)
        vectors = encoder.encode(req.inputs, normalize_embeddings=True).tolist()
    return {"embeddings": vectors}


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8002"))
