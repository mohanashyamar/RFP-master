"""Embedding provider implementations."""

from local_rag.providers.embedding.http_inference import HttpEmbeddingProvider
from local_rag.providers.embedding.jina_cloud import JinaCloudEmbeddingProvider

__all__ = ["HttpEmbeddingProvider", "JinaCloudEmbeddingProvider"]
