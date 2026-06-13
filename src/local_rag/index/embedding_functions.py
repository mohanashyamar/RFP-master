"""Chroma-compatible embedding function backed by the HTTP model server."""

from __future__ import annotations

import warnings

from chromadb import Documents, EmbeddingFunction, Embeddings

_DIMENSION_PROBE_TEXT = "__dimension_probe__"
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def _embedding_query_family_from_config() -> str:
    from local_rag import config

    explicit = (
        getattr(config, "EMBEDDING_QUERY_FAMILY", None)
        or getattr(config, "LOCAL_EMBEDDING_FAMILY", "auto")
        or "auto"
    )
    return str(explicit).strip().lower()


def _query_style_from_catalog(model_name: str | None) -> str | None:
    mid = (model_name or "").strip()
    if not mid:
        return None
    from local_rag.compatibility.catalog import get_model_spec

    spec = get_model_spec(mid)
    if spec is None:
        return None
    style = getattr(spec, "query_style", None)
    if style in ("bge", "plain"):
        return str(style)
    fam = (spec.embedding_family or "").strip().lower()
    if fam == "bge":
        return "bge"
    if fam in ("plain", "jina"):
        return "plain"
    return None


def resolve_embedding_query_family(model_name: str | None = None) -> str:
    """
    Query-embedding style for model-server HTTP calls: ``bge`` (query prefix) or ``plain``.

    Uses catalog ``query_style`` / ``embedding_family`` when set; otherwise config override.
    """
    explicit = _embedding_query_family_from_config()
    if explicit in ("bge", "plain"):
        return explicit
    if explicit == "qwen3":
        warnings.warn(
            "EMBEDDING_QUERY_FAMILY=qwen3 is deprecated; use bge or plain.",
            DeprecationWarning,
            stacklevel=2,
        )
        return "plain"
    from_catalog = _query_style_from_catalog(model_name)
    if from_catalog:
        return from_catalog
    return "plain"


def resolve_local_embedding_family(model_name: str | None = None) -> str:
    """Deprecated alias for :func:`resolve_embedding_query_family`."""
    return resolve_embedding_query_family(model_name)


def get_selected_embedding_model() -> str:
    from local_rag import config
    from local_rag.runtime_config.access import runtime_str

    scoped = runtime_str("EMBEDDING_MODEL", "").strip()
    if scoped:
        return scoped
    return config.EMBEDDING_MODEL


class ProviderBackedEmbeddingFunction(EmbeddingFunction):
    """Chroma adapter backed by the HTTP model server."""

    def __init__(self, model_name: str, provider, *, is_query: bool = False) -> None:
        self._model_name = model_name
        self._provider = provider
        self._is_query = is_query

    def __call__(self, input: Documents) -> Embeddings:
        texts = list(input)
        embed_family = resolve_embedding_query_family(self._model_name)
        if self._is_query and embed_family == "bge":
            texts = [BGE_QUERY_PREFIX + t for t in texts]
        return self._provider.embed_documents(texts)

    def get_embedding_dimension(self) -> int:
        return self._provider.dimension()
