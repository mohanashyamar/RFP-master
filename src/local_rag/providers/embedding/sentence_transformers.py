"""Local SentenceTransformer embedding provider."""

from __future__ import annotations

from typing import Any

from local_rag.embeddings.registry import effective_embedding_model
from local_rag.inference.hf_offline import hf_model_kwargs


class SentenceTransformersEmbedding:
    """EmbeddingProvider backed by a shared SentenceTransformer instance."""

    def __init__(self, model_ref: str, *, shared_model: Any | None = None) -> None:
        self._model_ref = model_ref.strip()
        self._load_ref = effective_embedding_model(self._model_ref)
        if shared_model is not None:
            self._model = shared_model
        else:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(
                self._load_ref,
                trust_remote_code=True,
                **hf_model_kwargs(),
            )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._model.encode(texts, normalize_embeddings=True)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        vector = self._model.encode([text], normalize_embeddings=True)[0]
        return vector.tolist()

    def dimension(self) -> int:
        return int(self._model.get_sentence_embedding_dimension())

    def model_name(self) -> str:
        return self._model_ref
