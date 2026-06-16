"""Rerank-only model-server container."""

from __future__ import annotations

import threading
from typing import Any

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

from common import (
    default_rerank_id,
    listen_host,
    listen_port,
    log_model_load_context,
    preload_enabled,
    resolve_local_model_ref,
    scan_local_model_ids,
    server_id,
)

app = FastAPI(title="SmartD Rerank Server")
_rerankers: dict[str, Any] = {}
_lock = threading.Lock()


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    model: str | None = None
    top_n: int = 10


def _get_reranker(model_id: str) -> Any:
    mid = (model_id or default_rerank_id()).strip()
    with _lock:
        if mid in _rerankers:
            return _rerankers[mid]
        from sentence_transformers import CrossEncoder

        cross = CrossEncoder(resolve_local_model_ref(mid), trust_remote_code=True)
        _rerankers[mid] = cross
        return cross


@app.on_event("startup")
def _startup() -> None:
    log_model_load_context("rerank")
    if preload_enabled():
        _get_reranker(default_rerank_id())


@app.get("/health")
def health() -> dict[str, str | bool | list[str]]:
    return {
        "status": "ok",
        "ready": True,
        "server_id": server_id(),
        "role": "rerank",
        "loaded_embedding_models": [],
        "loaded_reranker_models": sorted(_rerankers.keys()),
    }


@app.get("/capabilities")
def capabilities() -> dict[str, Any]:
    return {
        "server_id": server_id(),
        "role": "rerank",
        "policy": "lazy_hf",
        "defaults": {"embedding": "", "rerank": default_rerank_id()},
        "local_models": scan_local_model_ids(),
        "loaded": {"embedding": [], "rerank": sorted(_rerankers.keys())},
    }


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


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8003"))
