"""Chroma-compatible embedding functions (local SentenceTransformer only)."""

from __future__ import annotations

import warnings

from chromadb import Documents, EmbeddingFunction, Embeddings

from local_rag import config
from local_rag.inference.hf_offline import hf_model_kwargs

_DIMENSION_PROBE_TEXT = "__dimension_probe__"
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def resolve_local_embedding_family(model_name: str | None = None) -> str:
    """
    Local encode style: ``bge`` (query prefix), ``plain`` (no prefix), or ``auto``.

    ``auto`` uses BGE prefix when the model id contains ``bge``, otherwise plain.
    """
    explicit = (getattr(config, "LOCAL_EMBEDDING_FAMILY", "auto") or "auto").strip().lower()
    if explicit in ("bge", "plain"):
        return explicit
    if explicit == "qwen3":
        warnings.warn(
            "LOCAL_EMBEDDING_FAMILY=qwen3 is deprecated; use bge or plain.",
            DeprecationWarning,
            stacklevel=2,
        )
        return "plain"
    name = (model_name or getattr(config, "EMBEDDING_MODEL", "") or "").lower()
    if "bge" in name.replace("_", "-").replace("/", "-"):
        return "bge"
    return "plain"


def get_selected_embedding_provider() -> str:
    return "local"


def get_selected_embedding_model() -> str:
    return config.EMBEDDING_MODEL


class ChromaEmbeddingFunction(EmbeddingFunction):
    """ChromaDB embedding adapter: local SentenceTransformer (BGE and similar)."""

    def __init__(
        self,
        model_name: str,
        is_query: bool = False,
        shared_model=None,
        provider_override: str | None = None,
    ):
        del provider_override
        self._model_name = model_name
        if shared_model is not None:
            self._model = shared_model
        else:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(
                model_name, trust_remote_code=True, **hf_model_kwargs(),
            )
        self._is_query = is_query

    def __call__(self, input: Documents) -> Embeddings:
        texts = list(input)
        embed_family = resolve_local_embedding_family(self._model_name)
        if self._is_query and embed_family == "bge":
            prefixed = [BGE_QUERY_PREFIX + t for t in texts]
            vecs = self._model.encode(prefixed, normalize_embeddings=True)
        else:
            vecs = self._model.encode(texts, normalize_embeddings=True)
        return vecs.tolist()

    def get_embedding_dimension(self) -> int:
        vectors = self([_DIMENSION_PROBE_TEXT])
        if vectors is None or len(vectors) == 0 or len(vectors[0]) == 0:
            raise RuntimeError("Unable to infer embedding dimension from provider response.")
        return len(vectors[0])


class ProviderBackedEmbeddingFunction(EmbeddingFunction):
    """Chroma adapter backed by EmbeddingProvider (HTTP model server)."""

    def __init__(self, model_name: str, provider, *, is_query: bool = False) -> None:
        self._model_name = model_name
        self._provider = provider
        self._is_query = is_query

    def __call__(self, input: Documents) -> Embeddings:
        texts = list(input)
        embed_family = resolve_local_embedding_family(self._model_name)
        if self._is_query and embed_family == "bge":
            texts = [BGE_QUERY_PREFIX + t for t in texts]
        return self._provider.embed_documents(texts)

    def get_embedding_dimension(self) -> int:
        return self._provider.dimension()


class Qwen3EmbeddingFunction(ChromaEmbeddingFunction):
    """Deprecated alias — use :class:`ChromaEmbeddingFunction`."""

    def __init__(self, *args, **kwargs) -> None:
        warnings.warn(
            "Qwen3EmbeddingFunction is deprecated; use ChromaEmbeddingFunction.",
            DeprecationWarning,
            stacklevel=2,
        )
        super().__init__(*args, **kwargs)
