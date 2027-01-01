"""Official Python SDK for the Nexus RAG Platform."""

from nexus_rag.aio import AsyncNexusClient
from nexus_rag.client import NexusClient
from nexus_rag.errors import (
    NexusAPIError,
    NexusAuthError,
    NexusConflictError,
    NexusError,
    NexusNotFoundError,
    NexusRateLimitError,
    NexusStreamError,
    NexusTimeoutError,
)
from nexus_rag.models import Answer, Citation, RetrievalFilters, SearchResult
from nexus_rag.retry import RetryConfig

__all__ = [
    "Answer",
    "AsyncNexusClient",
    "Citation",
    "NexusAPIError",
    "NexusAuthError",
    "NexusClient",
    "NexusConflictError",
    "NexusError",
    "NexusNotFoundError",
    "NexusRateLimitError",
    "NexusStreamError",
    "NexusTimeoutError",
    "RetrievalFilters",
    "RetryConfig",
    "SearchResult",
]

__version__ = "0.1.0"
