"""Embedding-only model-server container."""

from __future__ import annotations

import threading
from typing import Any

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

from common import (
    default_embed_id,
    listen_host,
    listen_port,
    log_model_load_context,
    preload_enabled,
    resolve_local_model_ref,
    scan_local_model_ids,
    server_id,
)

app = FastAPI(title="SmartD Embed Server")
_embedders: dict[str, Any] = {}
_lock = threading.Lock()


class EmbedRequest(BaseModel):
    inputs: list[str]
    model: str | None = None


def _get_embedder(model_id: str) -> Any:
    mid = (model_id or default_embed_id()).strip()
    with _lock:
        if mid in _embedders:
            return _embedders[mid]
        from sentence_transformers import SentenceTransformer

        encoder = SentenceTransformer(resolve_local_model_ref(mid), trust_remote_code=True)
        _embedders[mid] = encoder
        return encoder


@app.on_event("startup")
def _startup() -> None:
    log_model_load_context("embed")
    if preload_enabled():
        _get_embedder(default_embed_id())


@app.get("/health")
def health() -> dict[str, str | bool | list[str]]:
    return {
        "status": "ok",
        "ready": True,
        "server_id": server_id(),
        "role": "embed",
        "loaded_embedding_models": sorted(_embedders.keys()),
        "loaded_reranker_models": [],
    }


@app.get("/capabilities")
def capabilities() -> dict[str, Any]:
    return {
        "server_id": server_id(),
        "role": "embed",
        "policy": "lazy_hf",
        "defaults": {"embedding": default_embed_id(), "rerank": ""},
        "local_models": scan_local_model_ids(),
        "loaded": {"embedding": sorted(_embedders.keys()), "rerank": []},
    }


@app.post("/embed")
def embed(req: EmbedRequest) -> dict:
    model_id = (req.model or default_embed_id()).strip()
    encoder = _get_embedder(model_id)
    vectors = encoder.encode(req.inputs, normalize_embeddings=True).tolist()
    return {"embeddings": vectors}


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8002"))
