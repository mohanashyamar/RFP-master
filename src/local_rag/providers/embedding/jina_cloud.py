"""Jina Cloud embeddings API provider."""

from __future__ import annotations

import threading

import httpx

from local_rag.providers.embedding.http_retry import post_json_with_retry

from local_rag.compatibility.catalog import get_model_spec
from local_rag.providers.inference_backend import (
    JINA_EMBEDDINGS_URL,
    jina_api_key,
    jina_cloud_model_id,
)

_EMBED_BATCH_SIZE = 64


class JinaCloudEmbeddingProvider:
    """EmbeddingProvider backed by https://api.jina.ai/v1/embeddings."""

    def __init__(self, model_id: str) -> None:
        self._catalog_model_id = model_id
        self._api_model_id = jina_cloud_model_id(model_id)
        self._dimension: int | None = None
        self._client_lock = threading.Lock()
        self._client: httpx.Client | None = None

    def _get_client(self) -> httpx.Client:
        with self._client_lock:
            if self._client is None:
                self._client = httpx.Client(timeout=120.0)
            return self._client

    def close(self) -> None:
        with self._client_lock:
            if self._client is not None:
                close_fn = getattr(self._client, "close", None)
                if callable(close_fn):
                    try:
                        close_fn()
                    except Exception:
                        pass
                self._client = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed_batch(texts, task="retrieval.passage")

    def embed_query(self, text: str) -> list[float]:
        rows = self._embed_batch([text], task="retrieval.query")
        return rows[0] if rows else []

    def dimension(self) -> int:
        if self._dimension is not None:
            return self._dimension
        spec = get_model_spec(self._catalog_model_id)
        if spec is not None and spec.dimensions:
            self._dimension = int(spec.dimensions)
            return self._dimension
        probe = self.embed_query("dimension probe")
        self._dimension = len(probe)
        return self._dimension

    def model_name(self) -> str:
        return self._catalog_model_id

    def _headers(self) -> dict[str, str]:
        key = jina_api_key(catalog_model_id=self._catalog_model_id)
        if not key:
            raise RuntimeError(
                f"Jina Cloud API key is not connected for model '{self._catalog_model_id}'. "
                "Connect the model under Platform → Organization defaults → Cloud inference models."
            )
        return {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _embed_batch(self, texts: list[str], *, task: str) -> list[list[float]]:
        if not texts:
            return []
        out: list[list[float]] = []
        for start in range(0, len(texts), _EMBED_BATCH_SIZE):
            chunk = texts[start : start + _EMBED_BATCH_SIZE]
            out.extend(self._post_embed(chunk, task=task))
        return out

    def _post_embed(self, texts: list[str], *, task: str) -> list[list[float]]:
        payload = {
            "model": self._api_model_id,
            "input": texts,
            "task": task,
        }
        client = self._get_client()
        response = post_json_with_retry(
            client,
            JINA_EMBEDDINGS_URL,
            payload=payload,
            headers=self._headers(),
        )
        data = response.json()
        self._record_usage(data, texts)
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise RuntimeError("Unexpected Jina embeddings response shape")
        sorted_rows = sorted(rows, key=lambda row: int(row.get("index", 0)) if isinstance(row, dict) else 0)
        vectors: list[list[float]] = []
        for row in sorted_rows:
            if not isinstance(row, dict) or "embedding" not in row:
                raise RuntimeError("Unexpected Jina embeddings row shape")
            vectors.append([float(v) for v in row["embedding"]])
        if len(vectors) != len(texts):
            raise RuntimeError("Jina embeddings response count mismatch")
        return vectors

    def _record_usage(self, data: object, texts: list[str]) -> None:
        from local_rag.telemetry.usage import get_usage_accumulator

        accumulator = get_usage_accumulator(create=True)
        if accumulator is None or not isinstance(data, dict):
            return
        usage = data.get("usage")
        reported = None
        if isinstance(usage, dict):
            reported = usage.get("total_tokens")
        accumulator.record_embed(texts=texts, reported_tokens=reported)
