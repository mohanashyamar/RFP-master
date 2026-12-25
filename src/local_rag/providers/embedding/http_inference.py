"""HTTP embedding provider for remote model servers."""

from __future__ import annotations

import os
import time

import httpx

from local_rag.compatibility.catalog import get_model_spec
from local_rag.models.routing import model_server_auth_headers, resolve_embedding_server_url, resolve_model_endpoint


class HttpEmbeddingProvider:
    """EmbeddingProvider backed by a remote inference server."""

    def __init__(self, model_id: str, *, model_path: str | None = None) -> None:
        self._model_id = model_id
        self._model_path = (model_path or "").strip() or model_id
        self._base_url = resolve_embedding_server_url(model_id)
        self._dimension: int | None = None

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._post_embed(texts)

    def embed_query(self, text: str) -> list[float]:
        rows = self._post_embed([text])
        return rows[0] if rows else []

    def dimension(self) -> int:
        if self._dimension is not None:
            return self._dimension
        spec = get_model_spec(self._model_id)
        if spec is not None and spec.dimensions:
            self._dimension = int(spec.dimensions)
            return self._dimension
        probe = self.embed_query("dimension probe")
        self._dimension = len(probe)
        return self._dimension

    def model_name(self) -> str:
        return self._model_id

    def _post_embed(self, texts: list[str]) -> list[list[float]]:
        if not self._base_url:
            raise RuntimeError("EMBEDDING_SERVER_URL or catalog server routing is not configured")
        endpoint = resolve_model_endpoint(self._model_id, role="embedding", default="/embed")
        url = f"{self._base_url.rstrip('/')}{endpoint}"
        payload = {"inputs": texts, "model": self._model_path}
        timeout = float(os.getenv("EMBED_HTTP_TIMEOUT_SECONDS", "120") or "120")
        started = time.perf_counter()
        headers = model_server_auth_headers()
        with httpx.Client(timeout=timeout) as client:
            response = client.post(url, json=payload, headers=headers) if headers else client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()
        from local_rag.telemetry.metrics import record_embed_latency

        record_embed_latency(
            provider=self._model_id,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )
        from local_rag.telemetry.usage import get_usage_accumulator

        accumulator = get_usage_accumulator(create=True)
        reported = None
        if isinstance(data, dict):
            usage = data.get("usage")
            if isinstance(usage, dict):
                reported = usage.get("total_tokens")
        if accumulator is not None:
            accumulator.record_embed(texts=texts, reported_tokens=reported)
        if isinstance(data, dict) and "embeddings" in data:
            return [[float(v) for v in row] for row in data["embeddings"]]
        if isinstance(data, list):
            return [[float(v) for v in row] for row in data]
        raise RuntimeError("Unexpected embedding server response shape")
