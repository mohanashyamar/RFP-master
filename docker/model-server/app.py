"""Per-container model inference server (lazy load by request model id)."""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="SmartD Model Server")
_embedders: dict[str, Any] = {}
_rerankers: dict[str, Any] = {}
_embedder_lock = threading.Lock()
_reranker_lock = threading.Lock()
_default_embed_id_cache: str = ""
_default_rerank_id_cache: str = ""


class EmbedRequest(BaseModel):
    inputs: list[str]
    model: str | None = None


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    model: str | None = None
    top_n: int = 10


def _server_id() -> str:
    return (os.getenv("SERVER_ID") or "model-server").strip()


def _read_json(path: Path) -> dict:
    import json

    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _default_from_registry_files() -> tuple[str, str]:
    servers_path = Path(os.getenv("SERVERS_JSON_PATH", "/app/models/servers.json"))
    server_id = _server_id()
    for row in _read_json(servers_path).get("servers") or []:
        if not isinstance(row, dict) or str(row.get("id", "")) != server_id:
            continue
        embed = str(row.get("default_embedding", "") or "").strip()
        rerank = str(row.get("default_reranker", "") or "").strip()
        if embed and rerank:
            return embed, rerank
    stacks_path = Path(os.getenv("SEARCH_STACKS_PATH", "/app/models/search_stacks.json"))
    data = _read_json(stacks_path)
    default_id = str(data.get("default_stack_id", "") or "").strip()
    stacks = data.get("stacks") if isinstance(data.get("stacks"), list) else []
    for row in stacks:
        if isinstance(row, dict) and str(row.get("id", "")) == default_id:
            return (
                str(row.get("embedding_model", "") or "").strip(),
                str(row.get("reranker_model", "") or "").strip(),
            )
    return "", ""


def _default_embed_id() -> str:
    global _default_embed_id_cache
    if _default_embed_id_cache:
        return _default_embed_id_cache
    env_val = os.getenv("EMBEDDING_MODEL", "").strip()
    stack_embed, _ = _default_from_registry_files()
    _default_embed_id_cache = env_val or stack_embed
    if not _default_embed_id_cache:
        raise RuntimeError("EMBEDDING_MODEL env or models/search_stacks.json default stack required")
    return _default_embed_id_cache


def _default_rerank_id() -> str:
    global _default_rerank_id_cache
    if _default_rerank_id_cache:
        return _default_rerank_id_cache
    env_val = os.getenv("RERANKER_MODEL", "").strip()
    _, stack_rerank = _default_from_registry_files()
    _default_rerank_id_cache = env_val or stack_rerank
    if not _default_rerank_id_cache:
        raise RuntimeError("RERANKER_MODEL env or models/search_stacks.json default stack required")
    return _default_rerank_id_cache


def _log_model_load_context() -> None:
    import logging

    cache = os.getenv("HF_HOME", "/app/.cache/huggingface")
    offline = os.getenv("HF_HUB_OFFLINE", "")
    logging.basicConfig(level=logging.INFO)
    logging.getLogger(__name__).info(
        "model-server startup | server_id=%s | HF_HOME=%s | HF_HUB_OFFLINE=%s",
        _server_id(),
        cache,
        offline,
    )


def _local_dir_name(model_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", model_id.strip()).strip("-")


def _hub_id_from_local_dir(dir_name: str) -> str:
    if "/" in dir_name:
        return dir_name
    idx = dir_name.find("-")
    if idx <= 0:
        return dir_name
    return f"{dir_name[:idx]}/{dir_name[idx + 1:]}"


def _resolve_local_model_ref(model_id: str) -> str:
    root = Path(os.getenv("LOCAL_MODELS_DIR", "/app/models/local"))
    if root.is_dir():
        candidate = root / _local_dir_name(model_id)
        if candidate.is_dir():
            return str(candidate)
    return model_id


def _scan_local_model_ids() -> list[str]:
    root = Path(os.getenv("LOCAL_MODELS_DIR", "/app/models/local"))
    if not root.is_dir():
        return []
    return sorted(_hub_id_from_local_dir(p.name) for p in root.iterdir() if p.is_dir())


def _get_embedder(model_id: str) -> Any:
    mid = (model_id or _default_embed_id()).strip()
    with _embedder_lock:
        if mid in _embedders:
            return _embedders[mid]
        from sentence_transformers import SentenceTransformer

        ref = _resolve_local_model_ref(mid)
        encoder = SentenceTransformer(ref, trust_remote_code=True)
        _embedders[mid] = encoder
        return encoder


def _get_reranker(model_id: str) -> Any:
    mid = (model_id or _default_rerank_id()).strip()
    with _reranker_lock:
        if mid in _rerankers:
            return _rerankers[mid]
        from sentence_transformers import CrossEncoder

        ref = _resolve_local_model_ref(mid)
        cross = CrossEncoder(ref, trust_remote_code=True)
        _rerankers[mid] = cross
        return cross


@app.on_event("startup")
def _startup() -> None:
    _log_model_load_context()
    if os.getenv("MODEL_SERVER_PRELOAD", "false").strip().lower() in {"1", "true", "yes"}:
        _get_embedder(_default_embed_id())
        _get_reranker(_default_rerank_id())


@app.get("/health")
def health() -> dict[str, str | bool | list[str]]:
    return {
        "status": "ok",
        "ready": True,
        "server_id": _server_id(),
        "loaded_embedding_models": sorted(_embedders.keys()),
        "loaded_reranker_models": sorted(_rerankers.keys()),
    }


@app.get("/capabilities")
def capabilities() -> dict[str, Any]:
    return {
        "server_id": _server_id(),
        "policy": "lazy_hf",
        "defaults": {
            "embedding": _default_embed_id(),
            "rerank": _default_rerank_id(),
        },
        "local_models": _scan_local_model_ids(),
        "loaded": {
            "embedding": sorted(_embedders.keys()),
            "rerank": sorted(_rerankers.keys()),
        },
    }


@app.post("/embed")
def embed(req: EmbedRequest) -> dict:
    model_id = (req.model or _default_embed_id()).strip()
    encoder = _get_embedder(model_id)
    vectors = encoder.encode(req.inputs, normalize_embeddings=True).tolist()
    return {"embeddings": vectors}


@app.post("/rerank")
def rerank(req: RerankRequest) -> dict:
    model_id = (req.model or _default_rerank_id()).strip()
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
    port = int(os.getenv("MODEL_SERVER_PORT", "8001"))
    uvicorn.run(app, host="0.0.0.0", port=port)
