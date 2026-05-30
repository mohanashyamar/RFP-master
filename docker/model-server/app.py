"""Minimal per-family model inference server."""

from __future__ import annotations

import os

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="SmartD Model Server")
_embed_model = None
_rerank_model = None


class EmbedRequest(BaseModel):
    inputs: list[str]
    model: str | None = None


class RerankRequest(BaseModel):
    query: str
    documents: list[str]
    model: str | None = None
    top_n: int = 10


@app.on_event("startup")
def _load_models() -> None:
    global _embed_model, _rerank_model
    family = os.getenv("MODEL_FAMILY", "bge").strip().lower()
    embed_id = os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3" if family == "bge" else "jinaai/jina-embeddings-v3")
    rerank_id = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3" if family == "bge" else "jinaai/jina-reranker-v3")
    from sentence_transformers import CrossEncoder, SentenceTransformer

    embed_ref = _resolve_local_model_ref(embed_id)
    rerank_ref = _resolve_local_model_ref(rerank_id)
    _embed_model = SentenceTransformer(embed_ref, trust_remote_code=True)
    _rerank_model = CrossEncoder(rerank_ref, trust_remote_code=True)


def _resolve_local_model_ref(model_id: str) -> str:
    import re
    from pathlib import Path

    root = Path(os.getenv("LOCAL_MODELS_DIR", "/app/models/local"))
    if root.is_dir():
        safe = re.sub(r"[^a-zA-Z0-9._-]+", "-", model_id.strip()).strip("-")
        candidate = root / safe
        if candidate.is_dir():
            return str(candidate)
    return model_id


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/embed")
def embed(req: EmbedRequest) -> dict:
    vectors = _embed_model.encode(req.inputs, normalize_embeddings=True).tolist()
    return {"embeddings": vectors}


@app.post("/rerank")
def rerank(req: RerankRequest) -> dict:
    pairs = [[req.query, doc] for doc in req.documents]
    scores = _rerank_model.predict(pairs).tolist()
    ranked = sorted(
        [{"index": idx, "score": float(scores[idx])} for idx in range(len(req.documents))],
        key=lambda row: row["score"],
        reverse=True,
    )
    return {"results": ranked[: req.top_n]}


if __name__ == "__main__":
    port = int(os.getenv("MODEL_SERVER_PORT", "8001"))
    uvicorn.run(app, host="0.0.0.0", port=port)
