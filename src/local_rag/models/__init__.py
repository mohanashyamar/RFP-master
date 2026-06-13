"""Model catalog and server routing."""

from local_rag.models.routing import (
    MODEL_SERVER_REGISTRY,
    catalog_server_for_model,
    list_known_server_ids,
    resolve_embedding_server_url,
    resolve_reranker_server_url,
    resolve_server_url,
)

__all__ = [
    "MODEL_SERVER_REGISTRY",
    "catalog_server_for_model",
    "list_known_server_ids",
    "resolve_embedding_server_url",
    "resolve_reranker_server_url",
    "resolve_server_url",
]
