"""Rerank-only model-server container."""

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
    default_rerank_id,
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
    run_rerank,
    trust_remote_code_enabled,
)


app = FastAPI(
    title="Nexus RAG Platform Rerank Server",
    lifespan=role_lifespan("rerank", lambda: _get_reranker(default_rerank_id())),
)
_rerankers: OrderedDict[str, Any] = OrderedDict()
_lock = threading.RLock()
_inference_limiter = InferenceLimiter()


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    model: str | None = None
    top_n: int = 10
    instruction: str | None = None


def _get_reranker(model_id: str) -> Any:
    mid = (model_id or default_rerank_id()).strip()
    with _lock:
        if mid in _rerankers:
            _rerankers.move_to_end(mid)
            return _rerankers[mid]
        from sentence_transformers import CrossEncoder

        resolved = resolve_local_model_ref(mid)
        require_local_weights(resolved, mid)
        cross = CrossEncoder(
            resolved,
            trust_remote_code=trust_remote_code_enabled(),
            local_files_only=local_files_only(),
        )
        _rerankers[mid] = cross
        _rerankers.move_to_end(mid)
        evict_ordered_cache(_rerankers, max_loaded_models())
        return cross


@app.get("/health")
def health() -> dict[str, str | bool | list[str]]:
    with _lock:
        loaded = sorted(_rerankers.keys())
    return health_payload(loaded_embedding=[], loaded_reranker=loaded, role="rerank")


@app.get("/capabilities", dependencies=[Depends(require_internal_auth)])
def capabilities() -> dict[str, Any]:
    with _lock:
        loaded = sorted(_rerankers.keys())
    return capabilities_payload(
        loaded_embedding=[],
        loaded_reranker=loaded,
        default_embedding="",
        default_rerank=default_rerank_id(),
        role="rerank",
    )


@app.post("/rerank", dependencies=[Depends(require_internal_auth)])
def rerank(req: RerankRequest) -> dict:
    return run_rerank(
        _get_reranker,
        _inference_limiter,
        query=req.query,
        documents=req.documents,
        model=req.model,
        top_n=req.top_n,
        instruction=req.instruction,
    )


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8003"))
