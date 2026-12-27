"""Embedding-only model-server container."""

from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI
from pydantic import BaseModel

from common import (
    InferenceLimiter,
    capabilities_payload,
    default_embed_id,
    evict_ordered_cache,
    health_payload,
    listen_host,
    listen_port,
    local_files_only,
    max_loaded_models,
    require_internal_auth,
    require_local_weights,
    resolve_local_model_ref,
    role_lifespan,
    run_embed,
    trust_remote_code_enabled,
)


app = FastAPI(
    title="Nexus RAG Platform Embed Server",
    lifespan=role_lifespan("embed", lambda: _get_embedder(default_embed_id())),
)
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
    return health_payload(loaded_embedding=loaded, loaded_reranker=[], role="embed")


@app.get("/capabilities", dependencies=[Depends(require_internal_auth)])
def capabilities() -> dict[str, Any]:
    with _lock:
        loaded = sorted(_embedders.keys())
    return capabilities_payload(
        loaded_embedding=loaded,
        loaded_reranker=[],
        default_embedding=default_embed_id(),
        default_rerank="",
        role="embed",
    )


@app.post("/embed", dependencies=[Depends(require_internal_auth)])
def embed(req: EmbedRequest) -> dict:
    return run_embed(_get_embedder, _inference_limiter, req.inputs, req.model)


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8002"))
