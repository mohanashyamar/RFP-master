"""Rerank-only model-server container."""

from __future__ import annotations

import gc
import hmac
import os
import threading
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from common import (
    default_rerank_id,
    download_disabled_message,
    enforce_model_download_policy,
    listen_host,
    listen_port,
    log_model_load_context,
    model_auto_download_allowed,
    preload_enabled,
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


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    model: str | None = None
    top_n: int = 10
    instruction: str | None = None


def _local_files_only() -> bool:
    return not model_auto_download_allowed()


def _require_local(resolved: str, model_id: str) -> None:
    """Fail fast instead of letting the loader reach out to the Hugging Face Hub."""
    if model_auto_download_allowed():
        return
    path = Path(resolved)
    if path.is_dir() and any(path.iterdir()):
        return
    raise RuntimeError(download_disabled_message(model_id))


def _get_reranker(model_id: str) -> Any:
    mid = (model_id or default_rerank_id()).strip()
    with _lock:
        if mid in _rerankers:
            _rerankers.move_to_end(mid)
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
        _rerankers.move_to_end(mid)
        evicted = False
        while len(_rerankers) > _max_loaded_models():
            _rerankers.popitem(last=False)
            evicted = True
        if evicted:
            gc.collect()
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


@app.get("/capabilities", dependencies=[Depends(_require_internal_auth)])
def capabilities() -> dict[str, Any]:
    with _lock:
        loaded = sorted(_rerankers.keys())
    return {
        "server_id": server_id(),
        "role": "rerank",
        "policy": "lazy_hf",
        "offline": not model_auto_download_allowed(),
        "max_loaded_models": _max_loaded_models(),
        "max_concurrency": _max_concurrency(),
        "defaults": {"embedding": "", "rerank": default_rerank_id()},
        "local_models": scan_local_model_ids(),
        "loaded": {"embedding": [], "rerank": loaded},
    }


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
    with _get_inference_semaphore():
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


if __name__ == "__main__":
    uvicorn.run(app, host=listen_host(), port=listen_port("8003"))
