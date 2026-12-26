"""Rerank-only model-server container."""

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
    default_rerank_id,
    effective_rerank_query,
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
    rank_rerank_scores,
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
    log_model_load_context("rerank")
    if preload_enabled():
        _get_reranker(default_rerank_id())
    yield


app = FastAPI(title="Nexus RAG Platform Rerank Server", lifespan=_lifespan)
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
    return {
        "status": "ok",
        "ready": True,
        "server_id": server_id(),
        "role": "rerank",
        "loaded_embedding_models": [],
        "loaded_reranker_models": loaded,
    }


@app.get("/capabilities", dependencies=[Depends(require_internal_auth)])
def capabilities() -> dict[str, Any]:
    with _lock:
        loaded = sorted(_rerankers.keys())
    return {
        "server_id": server_id(),
        "role": "rerank",
        "policy": "lazy_hf",
        "offline": not model_auto_download_allowed(),
        "max_loaded_models": max_loaded_models(),
        "max_concurrency": max_concurrency(),
        "defaults": {"embedding": "", "rerank": default_rerank_id()},
        "local_models": scan_local_model_ids(),
        "loaded": {"embedding": [], "rerank": loaded},
    }


@app.post("/rerank", dependencies=[Depends(require_internal_auth)])
def rerank(req: RerankRequest) -> dict:
    if not req.documents:
        return {"results": []}
    model_id = (req.model or default_rerank_id()).strip()
    effective_query = effective_rerank_query(req.query, req.instruction)
    with _inference_limiter.get():
        cross = _get_reranker(model_id)
        pairs = [[effective_query, doc] for doc in req.documents]
        raw_scores = cross.predict(pairs).tolist()
    return {"results": rank_rerank_scores(req.documents, raw_scores, req.top_n)}


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8003"))
