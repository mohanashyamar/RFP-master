"""Model catalog and server routing."""

from local_rag.models.routing import (
    catalog_server_for_model,
    resolve_embedding_server_url,
    resolve_reranker_server_url,
    resolve_server_url,
)
from local_rag.models.servers import list_server_ids, load_servers

__all__ = [
    "catalog_server_for_model",
    "list_server_ids",
    "load_servers",
    "resolve_embedding_server_url",
    "resolve_reranker_server_url",
    "resolve_server_url",
]
