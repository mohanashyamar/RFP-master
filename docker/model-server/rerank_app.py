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
    trust_remote_code_enabled,
)

app = FastAPI(title="Nexus RAG Platform Rerank Server")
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

        resolved = resolve_local_model_ref(mid)
        _require_local(resolved, mid)
        cross = CrossEncoder(
            resolved,
            trust_remote_code=trust_remote_code_enabled(),
            local_files_only=_local_files_only(),
        )
        _rerankers[mid] = cross
        return cross


@app.on_event("startup")
def _startup() -> None:
    from common import enforce_model_download_policy

    enforce_model_download_policy()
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


def _local_files_only() -> bool:
    from common import model_auto_download_allowed

    return not model_auto_download_allowed()


def _require_local(resolved: str, model_id: str) -> None:
    """Fail fast instead of letting the loader reach out to the Hugging Face Hub."""
    from pathlib import Path as _Path

    from common import download_disabled_message, model_auto_download_allowed

    if model_auto_download_allowed():
        return
    path = _Path(resolved)
    if path.is_dir() and any(path.iterdir()):
        return
    raise RuntimeError(download_disabled_message(model_id))
