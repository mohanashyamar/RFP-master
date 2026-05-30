"""HTTP cross-encoder reranker provider."""

from __future__ import annotations

import os

import httpx

from local_rag.models.routing import resolve_reranker_server_url


class HttpCrossEncoderReranker:
    """Score query-document pairs via remote reranker service."""

    def __init__(self, model_id: str) -> None:
        self._model_id = model_id
        self._base_url = resolve_reranker_server_url(model_id)

    def rerank(self, query: str, documents: list[str], *, top_n: int) -> list[tuple[int, float]]:
        if not documents:
            return []
        if not self._base_url:
            raise RuntimeError("RERANKER_SERVER_URL or catalog server routing is not configured")
        endpoint = os.getenv("RERANKER_SERVER_ENDPOINT", "/rerank").strip() or "/rerank"
        url = f"{self._base_url.rstrip('/')}{endpoint}"
        payload = {
            "query": query,
            "documents": documents,
            "model": self._model_id,
            "top_n": top_n,
        }
        with httpx.Client(timeout=120.0) as client:
            response = client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()
        rows = data.get("results") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            return [(index, 0.0) for index in range(min(top_n, len(documents)))]
        out: list[tuple[int, float]] = []
        for row in rows:
            if isinstance(row, dict):
                out.append((int(row.get("index", 0)), float(row.get("score", 0.0))))
            elif isinstance(row, (list, tuple)) and len(row) >= 2:
                out.append((int(row[0]), float(row[1])))
        return out[:top_n]

    def preload(self) -> bool:
        return bool(self._base_url)

    def is_ready(self) -> bool:
        return bool(self._base_url)
